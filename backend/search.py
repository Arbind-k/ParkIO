"""Read the audited ParkIO tables once, then compare eligible options on one local road search."""

from __future__ import annotations

import math
import re
from collections import defaultdict
from copy import deepcopy
from datetime import datetime, timedelta
from functools import lru_cache
from pathlib import Path
from time import perf_counter
from urllib.parse import urlencode

from . import BASE, HERE, community, shortlist, planner, events, restrictions as rules
from .walking import WalkNetwork
from .clock import Stay, hours_ok, local, local_now, valid, validate_interval, offset_table
from .geo import Places, RoadNetwork, SearchError, metres, norm, street
from .integrity import coordinates, read_csv, read_map, reconcile, unique_by, validate_rows
from .pricing import (
    METER_END,
    METER_START,
    benefit,
    brief_rate,
    facility_estimate,
    meter_quote,
)

OFFER_COLUMNS = (
    "offer_id location_id rate_id amount_cad eligibility days start_local end_local "
    "limit_minutes effective_date expiration_date use_policy"
)
DEFAULTS = {
    "duration_minutes": 120,
    "radius_km": 1.5,
    "limit": 5,
    "event": "unknown",
    "sort": "cheapest",
    "include_tips": True,
}
MAX_KM = 12
WAIT_SUGGESTION_MINUTES = 30
ORIGIN_LIMIT_M = 150
PARK_LANDMARK_LIMIT_M = 250
CAUTION_GAP_M = 40
FIELDS = set(DEFAULTS) | {
    "address",
    "latitude",
    "longitude",
    "lat",
    "lon",
    "lng",
    "arrival",
    "holiday",
}


def check_number(n, lo, hi, label, integer=False):
    if (
        isinstance(n, bool)
        or not isinstance(n, (int, float))
        or not lo <= n <= hi
        or (integer and not isinstance(n, int))
    ):
        raise SearchError(
            f"{label} must be "
            + ("an integer " if integer else "a number ")
            + f"between {lo} and {hi}."
        )
    return n


def parse_stay(req):
    t = req.get("arrival")
    if t is None:
        dt = local_now()
    else:
        if (
            not isinstance(t, str)
            or len(t) > 38
            or not re.fullmatch(
                r"\d{4}-\d\d-\d\d[T ]\d\d:\d\d(?::\d\d(?:\.\d{1,6})?)?(?:Z|[+-](?:[01]\d|2[0-3]):[0-5]\d)?",
                t,
            )
        ):
            raise SearchError("Use ISO date and time, for example 2026-12-22T18:00.")
        try:
            dt = local(datetime.fromisoformat(t.replace("Z", "+00:00")))
        except (ValueError, OverflowError):
            raise SearchError("Invalid arrival date or time.") from None
    if dt.second or dt.microsecond:
        raise SearchError(
            "Use whole minutes for arrival. Nonzero seconds would change billing boundaries."
        )
    duration = check_number(req["duration_minutes"], 1, 1440, "duration_minutes", True)
    if (
        dt.year not in (2026, 2027)
        or (dt + timedelta(minutes=duration - 1)).year > 2027
    ):
        raise SearchError(
            "This snapshot supports arrivals and parking periods in 2026 and 2027."
        )
    try:
        validate_interval(dt, duration)
    except ValueError as error:
        raise SearchError(str(error)) from None
    if req["event"] not in ("unknown", "regular", "event"):
        raise SearchError("event must be unknown, regular or event.")
    if req.get("holiday") is not None and not isinstance(req["holiday"], bool):
        raise SearchError("holiday must be true or false.")
    return Stay(dt, duration, req["event"], req.get("holiday"))


def shifted_stay(s: Stay, at_minutes: int):
    """Validate a proposed later arrival using the same rules as a new query."""
    if not s.start < at_minutes < 1440:
        return None
    h, m = divmod(at_minutes, 60)
    try:
        return parse_stay(
            dict(
                arrival=s.arrival.replace(hour=h, minute=m).isoformat(
                    timespec="minutes"
                ),
                duration_minutes=s.duration,
                event=s.event,
                holiday=s.holiday_override,
            )
        )
    except SearchError:
        return None


def pretty_block(label):
    label = label.title()
    return re.sub(r"^(\d+(?:-\d+)?) ", r"\1 block of ", label)


# A confirmed street takes priority over a closer but unrelated cross street.
# The named match must still fit the same 80 m limit as every other access.
REQUIRED_APPROACHES = frozenset(
    {
        "a9113",
        "a9149",
        "i116",
        "i2377",
        "precise-the-post-l5-l6",
        "precise-the-post-p1-p2",
    }
)

# Operator entrance notes that omit the street suffix or refer to a cross street.
ACCESS_STREETS = {
    "easy-161": "Expo Boulevard",
    "i118": "West Hastings Street",
    "i1790": "Pantages Lane",
    "i808": "Helmcken Street",
    "i1338": "Abbott St",
    "i1875": "Abbott St",
    "i1880": "Hornby St",
    "i696": "Smithe St",
    "i952": "Smithe St",
    "i723": "Burrard St",
    "i2354": "Prior St",
    "i1260": "Marinaside Crescent",
    "a9051": "Seymour St",
    "a9036": "Alberni St",
    "a9118": "West Cordova St",
    "i1292": "West Waterfront Rd",
    "precise-1501-haro-street": "Rosemary Brown Lane",
    "precise-1755-haro-street": "Rosemary Brown Lane",
}


def hint(site):
    entrance = site.get("entrance", "")
    # Named access roads override a building address. Match whole street tokens.
    if site.get("kind") == "street_meter":
        return site["address_label"]
    if site.get("location_id") in ACCESS_STREETS:
        return ACCESS_STREETS[site["location_id"]]
    if entrance.lower().startswith(("alley between", "laneway behind")):
        return ""
    if re.fullmatch(r"\d+ [a-zA-Z .]+", entrance):
        return entrance
    match = re.search(
        r"\b((?:[EWew] |West |East )?[A-Za-z]+ (?:street|st|blvd|rd|ave|way|dr))\b",
        entrance,
        re.I,
    )
    if match:
        return match.group(1)
    if "alley" in entrance.lower() or "lane" in entrance.lower():
        return ""
    return site["address_label"] if re.match(r"^\d+ ", site["address_label"]) else ""


@lru_cache(maxsize=2048)
def source_link(x, y):
    return "https://www.google.com/maps/search/?" + urlencode(
        {"api": 1, "query": f"{x},{y}"}
    )


def row_address(site, station=None):
    if station:
        return f"{station['name']}, Stanley Park"
    if site["kind"] == "street_meter":
        return pretty_block(site["address_label"])
    return site["address_label"]


def access_references(locations, osm):
    """Keep source rows intact. Only replace these two known misplaced pins."""
    sites = locations.copy()
    plaza = locations.get("i2377")
    if (
        plaza
        and coordinates(plaza) == (49.2862977, -123.1145522)
        and norm(plaza["address_label"]) == "655 richards st"
    ):
        points = {
            (y, x)
            for label, y, x in osm["addresses"]
            if norm(label) == "655 richards st"
        }
        if len(points) == 1:
            y, x = points.pop()
            sites["i2377"] = dict(
                plaza,
                latitude=y,
                longitude=x,
                access_note="Approximate address point for 655 Richards St. The listing pin conflicts with the address. Confirm the driveway and current access.",
            )

    upper = locations.get("precise-the-post-l5-l6")
    lower = locations.get("precise-the-post-p1-p2")
    if (
        upper
        and lower
        and coordinates(upper) == (49.2808154, -123.1145079)
        and coordinates(lower) == (49.2803051, -123.1139637)
        and street(upper["entrance"]) == street(lower["entrance"]) == "hamilton st"
    ):
        sites["precise-the-post-l5-l6"] = dict(
            upper,
            latitude=lower["latitude"],
            longitude=lower["longitude"],
            access_note="Approximate Hamilton St approach shared with the lower levels. The operator lists conflicting street numbers. Confirm the upper ramp.",
        )
    return sites


class Engine:
    def __init__(self, base=BASE):
        self.base = Path(base)
        # Pick one layout for the entire search engine. Never mix exports.
        legacy = (self.base / "01_Cleaned_Data").is_dir() and not (
            self.base / "parking_locations.csv"
        ).is_file()

        def read(name, cols, group="01_Cleaned_Data"):
            folder = self.base / group if legacy else self.base
            rows = read_csv(folder / (name + ".csv"), cols)
            if not rows and name in {"parking_locations", "parking_rates", "parking_hours"}:
                raise ValueError(f"{name}.csv contains no records.")
            validate_rows(name, rows, getattr(self, "locations", None))
            key = {
                "parking_restrictions": "restriction_id",
                "park_board_2027": "schedule_id",
                "free_parking": "offer_id",
                "conditional_offers": "offer_id",
                "stanley_park_stations": "station_id",
                "research_leads": "lead_id",
            }.get(name)
            if key:
                unique_by(rows, key)
            return rows

        self.locations = unique_by(
            read(
                "parking_locations",
                "location_id latitude longitude name kind address_label access use_policy "
                "source_checked_on vehicle rate_status entrance operator area operator_ref "
                "payment_zone hours_or_gate conditions review source_url verification_status "
                "ownership_evidence currency timezone rate_count restriction_count free_offer_count",
            ),
            "location_id",
        )
        self.meters = unique_by(
            read(
                "parking_meters",
                "location_id direction use_policy overnight_shortlist latitude longitude "
                "service_status vehicle_type ordinary_search full_sign_check credit_card",
            ),
            "location_id",
        )
        self.hours = unique_by(
            read(
                "parking_hours",
                "location_id hours_basis start_local end_local window_type days timezone",
            ),
            "location_id",
        )
        self.rates = defaultdict(list)
        rate_rows = read(
            "parking_rates",
            "rate_id location_id use_policy eligibility amount_cad days start_local end_local product "
            "upper_amount_cad minutes limit_minutes tax terms source_url currency season "
            "verification_status unit_limit_status window_type effective_date expiration_date",
        )
        for r in rate_rows:
            self.rates[r["location_id"]].append(r)
        free = read("free_parking", OFFER_COLUMNS + " type")
        restrictions = read(
            "parking_restrictions",
            "restriction_id location_id restriction days start_local end_local all_day requires_day_check",
        )
        self.free_meters = {
            r["location_id"]
            for r in free
            if r["type"] == "meter_off_hours"
            and r["use_policy"] == "conditions_only"
            and r["amount_cad"] == "0.00"
        }
        self.restrictions = defaultdict(list)
        for rule in restrictions:
            self.restrictions[rule["location_id"]].append(rule)
        self.restricted = set(self.restrictions)
        self.calendar = ()
        self.offers = read(
            "conditional_offers",
            OFFER_COLUMNS + " conditions source_url verification_status",
        )
        self.board = read(
            "park_board_2027",
            "schedule_id lot product approved_2027_cad effective_date source_url",
            "07_Historical_Data",
        )
        self.stations = read(
            "stanley_park_stations",
            "station_id location_id latitude longitude purchase_check day_pass_screen regular_car_check name notes source_url",
        )
        self.leads = read(
            "research_leads",
            "lead_id topic place issue reported_terms use_for_ranking source_url cross_check latitude longitude location_id",
            "05_Manual_Review",
        )
        reconcile(
            self.locations,
            self.meters,
            self.hours,
            rate_rows,
            restrictions,
            free,
            self.offers,
        )
        self.features = {
            k: rules.attributes(t, self.hours[k], self.meters.get(k))
            for k, t in self.locations.items()
        }
        # No request-time insertion when a facility has no products.
        self.rates = {k: self.rates.get(k, []) for k in self.locations}
        self.data_date = max(x["source_checked_on"] for x in self.locations.values())
        city = read_map(
            HERE / "assets/city.json.gz",
            {"addresses": list, "coverage": list, "junctions": list, "map": dict},
        )
        osm = read_map(
            HERE / "assets/roads.json.gz",
            {"as_of": str, "nodes": list, "edges": list, "turns": list, "addresses": list, "places": list},
        )
        self.roads = RoadNetwork(osm)
        self.walking = WalkNetwork(self.roads)
        # Only immutable drive trees are reused. Never cache a client's response.
        self._drive = lru_cache(maxsize=3)(self.roads.distances)
        self.road_date = osm["as_of"]
        self.route_sites = access_references(self.locations, osm)
        self.places = Places(city, osm, self.route_sites.values())
        self.base_map = city["map"]
        self.options = []
        self.snaps = {}
        for k, x in self.locations.items():
            p = x["use_policy"]
            if p == "meter_estimate":
                m = self.meters[k]
                if (
                    m["use_policy"] != "meter_estimate"
                    or m["ordinary_search"] != "TRUE"
                    or m["service_status"] != "In Service"
                    or m["vehicle_type"] != "Any Vehicle"
                    or m["overnight_shortlist"] != "TRUE"
                    or m["full_sign_check"]
                    or k in self.restricted
                ):
                    continue
            elif (
                p != "manual_comparison"
                or x["rate_status"] != "public_short_stay_listed"
            ):
                continue
            if x["vehicle"] != "Any Vehicle" or x["access"] not in (
                "public",
                "limited_public",
            ):
                continue
            if k == "easy-62":
                for stat in self.stations:
                    if stat["regular_car_check"] == "bus_area" or stat[
                        "purchase_check"
                    ] in ("closure", "disputed"):
                        continue
                    self.options.append(
                        (
                            k,
                            stat,
                            self.roads.snap(
                                *coordinates(stat), max_gap=self.roads.SNAP_LIMIT_M
                            ),
                        )
                    )
            else:
                self.options.append((k, None, self.site_snap(x)))
        self.options = [item for item in self.options if item[2] is not None]
        # Preserve screened inventory counts. Do not direct a driver to
        # another street for a meter intended for a specific block.
        self.unmatched_meters = frozenset(
            k
            for k, t, s in self.options
            if k in self.meters
            and street(hint(self.locations[k])) != self.roads.names[s.edge]
        )
        self._price = lru_cache(maxsize=4096)(self._compute_price)
        for o in self.offers:
            self.site_snap(self.locations[o["location_id"]])
        self.nearby = {}
        for k in self.snaps:
            t = self.route_sites[k]
            if k in self.meters or not any(c.isdigit() for c in t["address_label"]):
                nearby = self.places.nearby_address(
                    *coordinates(t),
                    street_hint=t["address_label"] if k in self.meters else "",
                )
                if nearby:
                    self.nearby[k] = nearby + ", Vancouver, BC"
        self.tip_points = []
        extras = community.extra_reports(self.locations, self.leads)
        for t in (*self.leads, *extras):
            if t["topic"] not in {
                "possible_free_curb",
                "local_curb_report",
                "possible_customer_free",
                "reddit_offer_unconfirmed",
                "reddit_curb_report",
                "reddit_checked",
            }:
                continue
            if t["latitude"] and t["longitude"]:
                y, x = coordinates(t)
            elif "·" in t["place"]:
                try:
                    p = self.places.resolve(t["place"].split("·")[-1].strip())
                except SearchError:
                    continue
                y, x = coordinates(p)
            else:
                continue
            self.tip_points.append(
                (t, y, x, self.roads.snap(y, x, max_gap=self.roads.SNAP_LIMIT_M))
            )

    def _compute_price(self, key, stay, station_id):
        """Immutable snapshot per engine. Never hand cached nested lists to callers."""
        if rules.interval_conflicts(self.restrictions.get(key, ()), stay):
            return None
        if key in self.meters:
            return meter_quote(self.rates[key], stay)
        station = (
            next((t for t in self.stations if t["station_id"] == station_id), None)
            if station_id
            else None
        )
        return facility_estimate(
            self.locations[key],
            self.rates[key],
            self.hours[key],
            stay,
            station,
            self.board,
        )

    def site_snap(self, x):
        k = x["location_id"]
        if k not in self.snaps:
            x = self.route_sites[k]
            self.snaps[k] = self.roads.snap(
                *coordinates(x),
                hint(x),
                max_gap=self.roads.SNAP_LIMIT_M,
                require_street=k in REQUIRED_APPROACHES,
            )
        return self.snaps[k]

    def origin(self, q):
        lat = [q[p] for p in ("latitude", "lat") if p in q]
        lon = [q[p] for p in ("longitude", "lon", "lng") if p in q]
        has_address = "address" in q
        if has_address and (lat or lon):
            raise SearchError("Send an address or a coordinate pair, not both.")
        if has_address:
            text = q["address"]
            if not isinstance(text, str) or not 2 <= len(text.strip()) <= 180:
                raise SearchError("Enter an address or a place name.")
            place = self.places.resolve(text)
        else:
            if len(lat) != 1 or len(lon) != 1:
                raise SearchError("Provide latitude and longitude or an address.")
            y = check_number(lat[0], -90, 90, "latitude")
            x = check_number(lon[0], -180, 180, "longitude")
            place = {
                "label": "Dropped pin",
                "latitude": y,
                "longitude": x,
                "source": "pin",
            }
        y, x = coordinates(place)
        if not self.places.boundary.contains(y, x):
            raise SearchError(
                "Outside coverage. Place the pin between Stanley Park, False Creek and Main Street.",
                422,
            )
        name = (
            place["label"]
            if place["source"]
            in (
                "City address",
                "address",
                "facility address",
                "entrance reference",
                "meter block, approximate",
            )
            else ""
        )
        # The named park is an area reference. Arbitrary dropped pins never get this exception.
        broad = (
            has_address
            and norm(text) == "stanley park"
            and place["source"] == "landmark"
        )
        limit = PARK_LANDMARK_LIMIT_M if broad else ORIGIN_LIMIT_M
        snap = self.roads.snap(y, x, name.split(" · ")[-1], max_gap=limit)
        if not snap:
            raise SearchError(
                f"No mapped car road within {limit} m. Move the pin closer to a street.",
                422,
            )
        return place, snap

    def metadata(self):
        return dict(
            currency="CAD",
            timezone="America/Vancouver",
            data_date=self.data_date,
            roads_as_of=self.road_date,
            vancouver_offsets=offset_table(),
            default_arrival=local_now().isoformat(timespec="minutes"),
            defaults=DEFAULTS.copy(),
            max_pin_gap_m=ORIGIN_LIMIT_M,
            max_access_gap_m=self.roads.SNAP_LIMIT_M,
            unmatched_meters=len(self.unmatched_meters),
            supported_years=[2026, 2027],
            live_availability=False,
            location_count=len(self.locations),
            screened_meters=sum(k in self.meters for k, _, _ in self.options),
            named_places=len(self.places.keys),
            network="© OpenStreetMap contributors · ODbL 1.0",
            city_credit="Contains information licensed under the Open Government Licence – Vancouver.",
        )

    def describe(self, k, station=None):
        t = self.route_sites[k]
        ref = station or t
        y, x = coordinates(ref)
        return dict(
            location_id=k,
            station_id=station["station_id"] if station else None,
            name=station["name"] if station else t["name"],
            address=row_address(t, station) + ", Vancouver, BC",
            address_type="station"
            if station
            else "block"
            if k in self.meters
            else "listing",
            nearby_address=self.nearby.get(k),
            area=t["area"],
            latitude=y,
            longitude=x,
            kind=t["kind"],
            operator=t["operator"],
            ownership_evidence=t["ownership_evidence"] or None,
            entrance=(station["notes"] if station else t["entrance"]) or None,
            side=self.meters[k]["direction"] or None if k in self.meters else None,
            payment_zone=t["payment_zone"] or None,
            lot_number=t["operator_ref"] if k not in self.meters else None,
            hours=t["hours_or_gate"] or None,
            conditions="Approximate block. Check the meter and zone at your space."
            if k in self.meters
            else t["conditions"] or None,
            review=t["review"] or None,
            source_url=station["source_url"] if station else t["source_url"],
            map_url=source_link(y, x),
            verification=t["verification_status"],
            public_quote_allowed=False,
            use_policy=t["use_policy"],
            availability="unknown",
        )

    def later_prices(self, row, s):
        """Reprice a full visit at each later band change on the arrival date."""
        k = row["location_id"]
        current = row["estimated_total_cad"]
        if current is None or current <= 0 or k == "easy-62":
            return []
        starts = (
            {"18:00", "22:00"}
            if k in self.meters
            else {r["start_local"] for r in row.get("tariffs", []) if r["start_local"]}
        )
        suggestions = []
        for clock in sorted(starts):
            hour, m = map(int, clock.split(":"))
            shifted = shifted_stay(s, hour * 60 + m)
            if not shifted or (k in self.meters and k not in self.free_meters):
                continue
            estimate = self._price(k, shifted, None)
            if (
                not estimate
                or estimate["estimated_total_cad"] is None
                or estimate["estimated_total_cad"] >= current
            ):
                continue
            new = estimate["estimated_total_cad"]
            suggestions.append(
                dict(
                    arrive_at=clock,
                    leave_at=shifted.stamp(shifted.end),
                    estimated_total_cad=new,
                    savings_cad=round(current - new, 2),
                    price_basis=estimate["price_basis"],
                    warnings=list(estimate["warnings"]),
                )
            )
        return suggestions

    def delay_suggestion(self, s, shifted, future):
        if not future:
            return None
        blocks = {}
        for distance, key in sorted(future.values()):
            site = self.locations[key]
            address = row_address(site, None) + ", Vancouver, BC"
            blocks.setdefault(
                address,
                dict(
                    location_id=key,
                    address=address,
                    payment_zone=site["payment_zone"],
                    driving_km=round(distance / 1000, 3),
                ),
            )
            if len(blocks) == 3:
                break
        return dict(
            wait_minutes=shifted.start - s.start,
            arrival=shifted.arrival.isoformat(timespec="minutes"),
            departure=(shifted.arrival + timedelta(minutes=s.duration)).isoformat(
                timespec="minutes"
            ),
            count=len(future),
            examples=list(blocks.values()),
            warning="Check signs and event restrictions. Pay on arrival if you park earlier.",
        )

    def search(self, query):
        if isinstance(query, dict) and query.get("view") in ("compact", "planner"):
            started = perf_counter()
            request = dict(query)
            plan = planner.parse(request) if request.pop("view") == "planner" else None
            request.setdefault("sort", "nearest")
            result = self._search(request, uncapped=False, compact=True, plan=plan)
            result["calculation_ms"] = round((perf_counter() - started) * 1000, 2)
            return result
        return self._search(query, uncapped=False)

    def compare_all(self, query):
        """Offline validation only. The HTTP endpoint always enforces the row cap."""
        return self._search(query, uncapped=True)

    def _search(self, query, *, uncapped, compact=False, plan=None):
        if not isinstance(query, dict):
            raise SearchError("Expected a JSON object.")
        if set(query) - FIELDS:
            raise SearchError("Unsupported search field.")
        q = {**DEFAULTS, **query}
        limit = check_number(q["limit"], 1, 20, "limit", True)
        radius = check_number(q["radius_km"], 0.01, MAX_KM, "radius_km")
        if compact and not plan and q["sort"] not in ("nearest", "cheapest", "walk", "drive"):
            raise SearchError("Choose nearest, cheapest, walk or drive.")
        if not compact and q["sort"] not in ("cheapest", "nearest"):
            raise SearchError("sort must be cheapest or nearest.")
        if not isinstance(q["include_tips"], bool):
            raise SearchError("include_tips must be true or false.")
        s = parse_stay(q)
        origin, start = self.origin(q)
        # Venue searches need nearby parking even when a one-way road makes the
        # drive longer than the radius. The original API remains road-based.
        direct = compact and q["sort"] != "drive"
        # One representable step protects inclusive km -> metres round trips.
        radius_m = math.nextafter(radius * 1000, math.inf)
        distance_tree = self._drive if plan else self.roads.distances
        drive = distance_tree(start, MAX_KM*1000 if direct else radius_m)
        if plan and plan["driver"]:
            _, driver_snap = self.origin(plan["driver"])
            plan["tree"] = self._drive(driver_snap, MAX_KM * 1000)
        pin = coordinates(origin)
        by_walk = compact and q["sort"] == "walk"
        if compact:
            walks = self.walking.to(
                pin, radius_m if by_walk else float("inf"), origin["label"]
            )

        def route_for(snap, point):
            if direct and metres(pin, point) > radius_m:
                return None
            route = drive.route(snap)
            if route and by_walk and walks.measure(point) is None:
                return None
            return route

        bins = {
            k: []
            for k in (
                "no_meter_fee",
                "paid",
                "check_price",
                "conditional_free",
                "community_tips",
                "event_rates",
            )
        }

        def add(group, row, snap, route):
            distance, state = route
            road = self.roads.edges[snap.edge][4]
            row.update(
                driving_km=round(distance / 1000, 3),
                approach_street=road or None,
                _distance=distance,
                _state=state,
                _snap=snap,
            )
            if compact:
                if by_walk:
                    row["_range_m"] = walks.measure(coordinates(row))
                else:
                    row["_range_m"] = metres(pin, coordinates(row)) if direct else distance
            bins[group].append(row)

        seen = set()
        # Reuse the same drive and request filters. Reprice the whole visit, even
        # when a particular meter is ineligible at the original time.
        shifted = (
            shifted_stay(s, METER_END)
            if s.start < METER_END and (plan or METER_END - s.start <= WAIT_SUGGESTION_MINUTES)
            and s.duration <= 1440 - METER_END + METER_START
            else None
        )
        future = {}
        upcoming = events.overlapping(self.calendar, shifted) if plan and shifted else []
        for k, station, snap in self.options:
            if k in self.unmatched_meters:
                continue
            route = route_for(snap, coordinates(station or self.route_sites[k]))
            if not route:
                continue
            t = self.locations[k]
            rates = self.rates[k]
            if k in self.meters:
                identity = (
                    t["latitude"],
                    t["longitude"],
                    t["payment_zone"],
                    self.meters[k]["direction"],
                )
                if shifted and k in self.free_meters:
                    alt = self._price(k, shifted, None)
                    if (
                        alt
                        and alt["price_basis"] == "off_hours_only"
                        and alt["estimated_total_cad"] == 0
                    ):
                        if not plan:
                            future.setdefault(identity, (route[0], k))
                        else:
                            attrs = self.features[k]
                            walk_m = walks.measure(coordinates(self.route_sites[k]))
                            if (not events.action(upcoming, k) and not attrs["limited_access"]
                                    and not attrs["access_uncertain"] and walk_m is not None
                                    and "Tax is extra." not in alt.get("warnings", ())
                                    and planner.qualifies(plan["filters"], attrs, walk_m, 0)):
                                future.setdefault(identity, (route[0], k))
                if k not in self.free_meters and (
                    s.start < METER_START or s.end > METER_END
                ):
                    continue
                price = self._price(k, s, None)
                if not price:
                    continue
                dedup = (identity, price["estimated_total_cad"])
                if dedup in seen and not (plan and plan["focus"] == k):
                    continue
                seen.add(dedup)
            else:
                hour = self.hours[k]
                price = self._price(k, s, station["station_id"] if station else None)
                if not price:
                    if s.event == "event" and hours_ok(k, hour, s):
                        event = [
                            brief_rate(r)
                            for r in rates
                            if r["product"].startswith("event")
                            and r["use_policy"] != "hold"
                            and valid(r, s.day)
                        ]
                        if event:
                            add(
                                "event_rates",
                                dict(
                                    self.describe(k),
                                    event_rates=event,
                                    estimated_total_cad=None,
                                    warnings=[
                                        "Event-specific pricing. Confirm the event and exact price with the operator."
                                    ],
                                ),
                                snap,
                                route,
                            )
                    continue
            group = {
                "off_hours_only": "no_meter_fee",
                "meter_minimum_unconfirmed": "check_price",
                "conflicting_rates": "check_price",
            }.get(price["price_basis"], "paid")
            add(group, {**self.describe(k, station), **price}, snap, route)
        for o in self.offers:
            k = o["location_id"]
            if not benefit(o, s, self.hours[k]):
                continue
            snap = self.snaps[k]
            route = route_for(snap, coordinates(self.route_sites[k]))
            if not route:
                continue
            offer = {
                **self.describe(k),
                "offer_id": o["offer_id"],
                "eligibility": o["eligibility"],
                "conditions": o["conditions"],
                "limit_minutes": int(o["limit_minutes"])
                if o["limit_minutes"]
                else None,
                "from": o["start_local"] or None,
                "until": o["end_local"] or None,
                "days": o["days"],
                "valid_through": o["expiration_date"] or None,
                "estimated_total_cad": None,
                "if_qualified_cad": 0,
                "verification": o["verification_status"],
                "source_url": o["source_url"],
                "price_basis": "conditions_only",
                "warnings": [
                    "Only for eligible visitors. Confirm hours, purchase and validation requirements."
                ],
            }
            add("conditional_free", offer, snap, route)
        if q["include_tips"]:
            for t, y, x, snap in self.tip_points:
                if t.get("compact_only") and not compact:
                    continue
                route = route_for(snap, (y, x))
                if not route:
                    continue
                related = self.locations.get(t["location_id"], {})
                label = (
                    related.get("address_label") or t["place"].split("·")[-1].strip()
                )
                if label == "Stanley Park roads and lots":
                    label = "Stanley Park, Aquarium entrance area"
                add(
                    "community_tips",
                    dict(
                        lead_id=t["lead_id"],
                        **({"_related": t["location_id"]} if compact else {}),
                        name=t["place"],
                        address=label + ", Vancouver, BC",
                        latitude=y,
                        longitude=x,
                        topic=t["topic"],
                        reported_terms=t["reported_terms"],
                        review=t["issue"],
                        source_url=t["source_url"],
                        cross_check=t["cross_check"] or None,
                        map_url=source_link(y, x),
                        estimated_total_cad=None,
                        price_basis="unranked_tip",
                        use_for_ranking=False,
                        warnings=[
                            "Unverified report or correction. Check signs and current terms. No parking entitlement."
                        ],
                    ),
                    snap,
                    route,
                )

        def by_distance(r):
            return (
                r["_distance"],
                r.get("location_id", ""),
                r.get("station_id") or "",
                r.get("offer_id", ""),
                r.get("lead_id", ""),
            )

        def by_cost(r):
            return (r["estimated_total_cad"], *by_distance(r))

        def first(lst):
            return lst[0] if lst else None

        def annotate(r):
            point = r["_snap"]
            if "access_point" in r:
                return
            site = self.route_sites.get(r.get("location_id"))
            expected = street(hint(site)) if site and not r.get("station_id") else ""
            mismatch = bool(expected and expected != self.roads.names[point.edge])
            edge = self.roads.edges[point.edge]
            flagged = (
                bool(site and site.get("access_note"))
                or point.gap > CAUTION_GAP_M
                or mismatch
                or edge[-1] in ("service", "trunk")
                or "viaduct" in edge[4].lower()
            )
            r["warnings"] = list(r["warnings"])
            if "meter_payment" in r:
                r["meter_payment"] = dict(r["meter_payment"])
            if site and site.get("access_note"):
                r["access_note"] = site["access_note"]
                r["warnings"].append(r["access_note"])
            elif flagged:
                r["warnings"].append(
                    "Approximate access. Check the entrance, street and level before driving."
                )
            if mismatch:
                r["warnings"].append(
                    "The approach differs from the listed street or entrance reference."
                )
            r.update(
                access_point=point.point,
                destination_snap_m=round(point.gap, 3),
                drive_m=round(r["_distance"], 6),
                straight_line_m=round(metres(coordinates(origin), coordinates(r)), 3),
                access_confidence="review" if flagged else "approximate",
                price_status="estimate"
                if r.get("estimated_total_cad") is not None
                else "unknown",
            )

        road = self.roads.edges[start.edge][4] or "Unnamed access road"
        if origin["source"] in ("pin", "intersection", "landmark"):
            nearest_label = self.places.nearby_address(*coordinates(origin))
            origin = {
                **origin,
                "nearby_address": nearest_label + ", Vancouver, BC"
                if nearest_label
                else None,
            }

        if plan:
            return planner.build(self, plan, bins, q, s, origin, road, drive, annotate,
                                 self.delay_suggestion(s, shifted, future), walks, parse_stay)
        if compact:
            return shortlist.build(
                bins, q, s, origin, road, drive, annotate, self.later_prices,
                self.delay_suggestion(s, shifted, future), walks,
            )

        for items in bins.values():
            items.sort(key=by_distance)

        def summary(r):
            if not r:
                return None
            annotate(r)
            return {
                k: r.get(k)
                for k in (
                    "location_id",
                    "station_id",
                    "name",
                    "address",
                    "nearby_address",
                    "side",
                    "latitude",
                    "longitude",
                    "map_url",
                    "source_url",
                    "driving_km",
                    "drive_m",
                    "straight_line_m",
                    "access_point",
                    "destination_snap_m",
                    "access_confidence",
                    "access_note",
                    "approach_street",
                    "availability",
                    "price_status",
                    "estimated_total_cad",
                    "price_basis",
                    "entrance",
                    "kind",
                    "operator",
                    "hours",
                    "discount",
                    "savings_cad",
                    "conditions",
                    "payment_zone",
                    "meter_payment",
                    "warnings",
                )
            }

        paid = bins["paid"]
        nearest = first(paid)
        cheapest = min(paid, key=by_cost, default=None)
        if q["sort"] == "cheapest":
            paid.sort(key=by_cost)
        best = dict(
            nearest_no_meter_fee=summary(first(bins["no_meter_fee"])),
            nearest_paid=summary(nearest),
            cheapest_paid=summary(cheapest),
        )
        counts = {name: len(items) for name, items in bins.items()}
        for key, items in bins.items():
            if not uncapped:
                del items[limit:]
            for r in items:
                annotate(r)
                r.pop("_distance")
                # Only the selected rows need detached mutable pricing details.
                for field in ("breakdown", "tariffs", "event_rates", "schedule"):
                    if field in r:
                        r[field] = deepcopy(r[field])
                if key == "paid":
                    r["cheaper_starts_today"] = self.later_prices(r, s)
                point = r.pop("_snap")
                r["road_path"] = drive.path(point, r.pop("_state"))

        notices = [
            "Driving distance follows the mapped car roads between the matched points. Dotted gaps are excluded. No walking route, live vacancy, traffic or temporary closures.",
            "Prices are estimates in CAD. Check the signs, vehicle eligibility and any gate or event conditions.",
        ]
        start_edge = self.roads.edges[start.edge]
        caution = (
            origin.get("address_spread_m", 0) > CAUTION_GAP_M
            or start.gap > CAUTION_GAP_M
            or start_edge[-1] in ("service", "trunk")
            or "viaduct" in road.lower()
        )
        if caution:
            notices.insert(
                0,
                f"Drive starts on {road}, {start.gap:.0f} m from your pin. Verify the street and level or move the pin.",
            )
        if origin.get("address_spread_m"):
            spread = origin["address_spread_m"]
            notices.insert(
                0,
                f"Multiple civic points span {spread:.0f} m. Verify the pin or drag it to the desired entrance.",
            )
        if s.date_at((s.end - 1) // 1440).year == 2027:
            notices.append(
                "2027 search uses the approved Park Board changes where available. Other prices use the 2026 snapshot unless dated."
            )
        if not paid and not bins["no_meter_fee"]:
            notices.insert(
                0,
                "Prices need confirmation. Check the app or machine before parking."
                if bins["check_price"]
                else "No eligible priced option in range for this stay. Try a larger driving radius or a shorter stay.",
            )
        return dict(
            origin={
                **origin,
                "road": road,
                "road_point": start.point,
                "snap_distance_m": round(start.gap, 3),
                "snap_confidence": "review" if caution else "approximate",
            },
            distance_basis="shortest_mapped_drive_excluding_snap_gaps",
            arrival=s.arrival.isoformat(timespec="minutes"),
            departure=(s.arrival + timedelta(minutes=s.duration)).isoformat(
                timespec="minutes"
            ),
            currency="CAD",
            timezone="America/Vancouver",
            holiday=s.holiday(),
            event=s.event,
            sort=q["sort"],
            radius_km=radius,
            duration_minutes=s.duration,
            live_availability=False,
            as_of=self.data_date,
            counts=counts,
            best=best,
            free_later=self.delay_suggestion(s, shifted, future),
            notices=notices,
            **bins,
        )
