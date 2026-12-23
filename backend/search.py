"""Read the audited ParkIO tables once, then compare eligible options on one local road search."""

from __future__ import annotations

import csv
import gzip
import json
import re
from collections import defaultdict
from datetime import datetime, timedelta
from pathlib import Path
from urllib.parse import urlencode

from .clock import Stay, hours_ok, local, local_now, valid
from .geo import Places, RoadNetwork, SearchError, inside
from .pricing import benefit, brief_rate, facility_estimate, meter_estimate

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
BASE = ROOT / "ParkIO_Cleaned_Data"
DEFAULTS = {
    "duration_minutes": 120,
    "radius_km": 1.5,
    "limit": 5,
    "event": "unknown",
    "sort": "cheapest",
    "include_tips": True,
}
MAX_KM = 12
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


def read_csv(path, columns):
    with path.open(encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        missing = set(columns.split()) - set(reader.fieldnames or [])
        if missing:
            raise ValueError(f"{path.name} lacks {', '.join(sorted(missing))}")
        return list(reader)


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
                r"\d{4}-\d\d-\d\d[T ]\d\d:\d\d(?::\d\d(?:\.\d{1,6})?)?(?:Z|[+-]\d\d:\d\d)?",
                t,
            )
        ):
            raise SearchError("Use ISO date and time, for example 2026-12-22T18:00.")
        try:
            dt = local(datetime.fromisoformat(t.replace("Z", "+00:00"))).replace(
                second=0, microsecond=0
            )
        except (ValueError, OverflowError):
            raise SearchError("Invalid arrival date or time.") from None
    duration = check_number(req["duration_minutes"], 1, 1440, "duration_minutes", True)
    if (
        dt.year not in (2026, 2027)
        or (dt + timedelta(minutes=duration - 1)).year > 2027
    ):
        raise SearchError(
            "This snapshot supports arrivals and parking periods in 2026 and 2027."
        )
    transition = datetime(2026, 3, 8, 2)
    if (
        dt < transition + timedelta(hours=1)
        and dt + timedelta(minutes=duration) > transition
    ):
        raise SearchError(
            "This stay includes the March 2026 clock change. Choose a time outside that transition."
        )
    if req["event"] not in ("unknown", "regular", "event"):
        raise SearchError("event must be unknown, regular or event.")
    if req.get("holiday") is not None and not isinstance(req["holiday"], bool):
        raise SearchError("holiday must be true or false.")
    return Stay(dt, duration, req["event"], req.get("holiday"))


def unique_by(rows, key):
    out = {r[key]: r for r in rows}
    if len(rows) != len(out):
        raise ValueError("Duplicate " + key)
    return out


def coordinates(row):
    return float(row["latitude"]), float(row["longitude"])


def pretty_block(label):
    label = label.title()
    return re.sub(r"^(\d+(?:-\d+)?) ", r"\1 block of ", label)


# Operator entrance notes that omit the street suffix or refer to a cross street.
ACCESS_STREETS = {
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


class Engine:
    def __init__(self, base=BASE):
        self.base = Path(base)

        def read(name, cols, group="01_Cleaned_Data"):
            return read_csv(self.base / group / (name + ".csv"), cols)

        self.locations = unique_by(
            read(
                "parking_locations",
                "location_id latitude longitude name kind address_label access use_policy",
            ),
            "location_id",
        )
        self.meters = unique_by(
            read(
                "parking_meters", "location_id direction use_policy overnight_shortlist"
            ),
            "location_id",
        )
        self.hours = unique_by(
            read("parking_hours", "location_id hours_basis start_local end_local"),
            "location_id",
        )
        self.rates = defaultdict(list)
        for r in read(
            "parking_rates",
            "rate_id location_id use_policy eligibility amount_cad days start_local end_local product",
        ):
            if r["location_id"] not in self.locations:
                raise ValueError("Orphan rate " + r["rate_id"])
            self.rates[r["location_id"]].append(r)
        self.free_meters = {
            r["location_id"]
            for r in read("free_parking", "location_id type amount_cad use_policy")
            if r["type"] == "meter_off_hours"
            and r["use_policy"] == "conditions_only"
            and r["amount_cad"] == "0.00"
        }
        self.restricted = {
            r["location_id"]
            for r in read("parking_restrictions", "location_id restriction")
        }
        self.offers = read(
            "conditional_offers",
            "offer_id location_id eligibility conditions amount_cad",
        )
        self.board = read(
            "park_board_2027",
            "lot product approved_2027_cad effective_date",
            "07_Historical_Data",
        )
        self.stations = read(
            "stanley_park_stations",
            "station_id location_id latitude longitude purchase_check day_pass_screen regular_car_check",
        )
        self.leads = read(
            "research_leads",
            "lead_id topic place issue reported_terms use_for_ranking",
            "05_Manual_Review",
        )
        self.data_date = max(x["source_checked_on"] for x in self.locations.values())
        city = json.loads(gzip.decompress((HERE / "assets/city.json.gz").read_bytes()))
        osm = json.loads(gzip.decompress((HERE / "assets/roads.json.gz").read_bytes()))
        self.roads = RoadNetwork(osm)
        self.road_date = osm["as_of"]
        self.places = Places(city, osm, self.locations.values())
        self.base_map = city["map"]
        self.options = []
        self.snaps = {}
        for k, x in self.locations.items():
            p = x["use_policy"]
            if p == "meter_estimate":
                m = self.meters[k]
                if (
                    m["use_policy"] != "meter_estimate"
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
                        (k, stat, self.roads.snap(*coordinates(stat), max_gap=180))
                    )
            else:
                self.options.append((k, None, self.site_snap(x)))
        for o in self.offers:
            self.site_snap(self.locations[o["location_id"]])
        self.nearby = {}
        for k in self.snaps:
            t = self.locations[k]
            if k in self.meters or not any(c.isdigit() for c in t["address_label"]):
                nearby = self.places.nearby_address(
                    *coordinates(t),
                    street_hint=t["address_label"] if k in self.meters else "",
                )
                if nearby:
                    self.nearby[k] = nearby + ", Vancouver, BC"
        self.tip_points = []
        for t in self.leads:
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
            self.tip_points.append((t, y, x, self.roads.snap(y, x, max_gap=180)))

    def site_snap(self, x):
        k = x["location_id"]
        if k not in self.snaps:
            self.snaps[k] = self.roads.snap(*coordinates(x), hint(x), max_gap=180)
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
        if not inside(y, x, self.places.coverage):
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
        snap = self.roads.snap(y, x, name.split(" · ")[-1], max_gap=550)
        if not snap:
            raise SearchError(
                "No nearby public road could be matched. Move the pin closer to a street.",
                422,
            )
        return place, snap

    def metadata(self):
        return dict(
            currency="CAD",
            timezone="America/Vancouver",
            data_date=self.data_date,
            roads_as_of=self.road_date,
            default_arrival=local_now().isoformat(timespec="minutes"),
            defaults=DEFAULTS,
            live_availability=False,
            location_count=len(self.locations),
            screened_meters=sum(k in self.meters for k, _, _ in self.options),
            named_places=len(self.places.keys),
            network="© OpenStreetMap contributors · ODbL 1.0",
            city_credit="Contains information licensed under the Open Government Licence – Vancouver.",
        )

    def describe(self, k, station=None):
        t = self.locations[k]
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
        rates = self.rates[k]
        starts = (
            {"18:00", "22:00"}
            if k in self.meters
            else {r["start_local"] for r in row.get("tariffs", []) if r["start_local"]}
        )
        suggestions = []
        for clock in sorted(starts):
            hour, m = map(int, clock.split(":"))
            if hour >= 24 or hour * 60 + m <= s.start:
                continue
            shifted = Stay(
                s.arrival.replace(hour=hour, minute=m),
                s.duration,
                s.event,
                s.holiday_override,
            )
            if shifted.date_at((shifted.end - 1) // 1440).year > 2027:
                continue
            if k in self.meters:
                if k not in self.free_meters:
                    continue
                estimate = meter_estimate(rates, shifted)
            else:
                estimate = facility_estimate(
                    self.locations[k], rates, self.hours[k], shifted, board=self.board
                )
            if not estimate or estimate["estimated_total_cad"] >= current:
                continue
            new = estimate["estimated_total_cad"]
            suggestions.append(
                dict(
                    arrive_at=clock,
                    leave_at=shifted.stamp(shifted.end),
                    estimated_total_cad=new,
                    savings_cad=round(current - new, 2),
                    price_basis=estimate["price_basis"],
                    warnings=estimate["warnings"],
                )
            )
        return suggestions

    def search(self, query):
        if not isinstance(query, dict):
            raise SearchError("Expected a JSON object.")
        if set(query) - FIELDS:
            raise SearchError(
                "Unsupported field " + str(next(iter(set(query) - FIELDS)))[:50]
            )
        q = {**DEFAULTS, **query}
        limit = check_number(q["limit"], 1, 20, "limit", True)
        radius = check_number(q["radius_km"], 0.01, MAX_KM, "radius_km")
        if q["sort"] not in ("cheapest", "nearest"):
            raise SearchError("sort must be cheapest or nearest.")
        if not isinstance(q["include_tips"], bool):
            raise SearchError("include_tips must be true or false.")
        s = parse_stay(q)
        origin, start = self.origin(q)
        drive = self.roads.distances(start, radius * 1000)
        bins = {
            k: []
            for k in (
                "no_meter_fee",
                "paid",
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
            bins[group].append(row)

        seen = set()
        for k, station, snap in self.options:
            route = drive.route(snap)
            if not route:
                continue
            t = self.locations[k]
            rates = self.rates[k]
            if k in self.meters:
                if k not in self.free_meters and (s.start < 540 or s.end > 1320):
                    continue
                price = meter_estimate(rates, s)
                if not price:
                    continue
                dedup = (
                    t["latitude"],
                    t["longitude"],
                    t["payment_zone"],
                    price["estimated_total_cad"],
                    self.meters[k]["direction"],
                )
                if dedup in seen:
                    continue
                seen.add(dedup)
            else:
                hour = self.hours[k]
                price = facility_estimate(t, rates, hour, s, station, self.board)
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
            group = (
                "no_meter_fee" if price["price_basis"] == "off_hours_only" else "paid"
            )
            add(group, {**self.describe(k, station), **price}, snap, route)
        for o in self.offers:
            k = o["location_id"]
            if not benefit(o, s, self.hours[k]):
                continue
            snap = self.snaps[k]
            route = drive.route(snap)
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
                route = drive.route(snap)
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
        for group, items in bins.items():
            items.sort(key=lambda r: r["_distance"])

        def by_cost(r):
            return (r["estimated_total_cad"], r["_distance"])

        def first(lst):
            return lst[0] if lst else None

        def summary(r):
            if not r:
                return None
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
            del items[limit:]
            for r in items:
                r.pop("_distance")
                if key == "paid":
                    r["cheaper_starts_today"] = self.later_prices(r, s)
                point = r.pop("_snap")
                r["road_path"] = drive.path(point, r.pop("_state"))
                if point.gap > 60:
                    r["warnings"].append(
                        "Access point is approximate. Confirm the street and entrance."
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
        notices = [
            "Driving distance runs from the nearest mapped road at the pin to the parking access point. No live vacancy, traffic or temporary closures.",
            "Prices are estimates in CAD. Check the signs, vehicle eligibility and any gate or event conditions.",
        ]
        if start.gap > 60:
            notices.insert(
                0, "The pin is away from a mapped road. Routing begins on " + road + "."
            )
        if s.day.year == 2027:
            notices.append(
                "2027 search uses the approved Park Board changes where available. Other prices use the 2026 snapshot unless dated."
            )
        if not paid and not bins["no_meter_fee"]:
            notices.insert(
                0,
                "No eligible priced option in range for this stay. Try a larger driving radius or a shorter stay.",
            )
        return dict(
            origin={**origin, "road": road, "road_point": start.point},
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
            notices=notices,
            **bins,
        )
