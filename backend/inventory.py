"""One validated Vancouver export and its shared, read-only search indexes."""

from collections import defaultdict
from functools import lru_cache
from pathlib import Path

from . import HERE, community, restrictions
from .access import REQUIRED_APPROACHES, access_references, hint, row_address, source_link
from .geo import Places, RoadNetwork, SearchError, street
from .integrity import coordinates, read_csv, read_map, reconcile, unique_by, validate_rows
from .pricing import facility_estimate, meter_covers, meter_quote
from .walking import WalkNetwork


OFFER_COLUMNS = (
    "offer_id location_id rate_id amount_cad eligibility days start_local end_local "
    "limit_minutes effective_date expiration_date use_policy"
)

PRIMARY_KEYS = {
    "parking_restrictions": "restriction_id",
    "park_board_2027": "schedule_id",
    "free_parking": "offer_id",
    "conditional_offers": "offer_id",
    "stanley_park_stations": "station_id",
    "research_leads": "lead_id",
}


def export_folders(base):
    """Resolve all three sources together. A flat snapshot always wins."""
    clean = base / "01_Cleaned_Data"
    if (base / "parking_locations.csv").is_file() or not clean.is_dir():
        return base, base, base
    return clean, base / "07_Historical_Data", base / "05_Manual_Review"


def table(folder, name, columns, locations=None):
    rows = read_csv(folder / (name + ".csv"), columns)
    if not rows and name in {"parking_locations", "parking_rates", "parking_hours"}:
        raise ValueError(f"{name}.csv contains no records.")
    validate_rows(name, rows, locations)
    if name in PRIMARY_KEYS:
        unique_by(rows, PRIMARY_KEYS[name])
    return rows


def by_location(rows):
    index = defaultdict(list)
    for row in rows:
        index[row["location_id"]].append(row)
    return dict(index)


class Inventory:
    def __init__(self, base):
        self.base = Path(base)
        self._load_tables(*export_folders(self.base))
        self._load_networks()
        self._index_access()
        self.tip_points = list(self._map_reports())
        # Quote entries stay private to the engine. Output builders copy mutable parts.
        self.quote = lru_cache(maxsize=4096)(self._compute_price)

    def _load_tables(self, clean, historical, review):
        self.locations = unique_by(
            table(
                clean,
                "parking_locations",
                "location_id latitude longitude name kind address_label access use_policy "
                "source_checked_on vehicle rate_status entrance operator area operator_ref "
                "payment_zone hours_or_gate conditions review source_url verification_status "
                "ownership_evidence currency timezone rate_count restriction_count free_offer_count",
            ),
            "location_id",
        )
        self.meters = unique_by(
            table(
                clean,
                "parking_meters",
                "location_id direction use_policy overnight_shortlist latitude longitude "
                "service_status vehicle_type ordinary_search full_sign_check credit_card", self.locations,
            ),
            "location_id",
        )
        self.hours = unique_by(
            table(
                clean,
                "parking_hours",
                "location_id hours_basis start_local end_local window_type days timezone", self.locations,
            ),
            "location_id",
        )
        rate_rows = table(
            clean,
            "parking_rates",
            "rate_id location_id use_policy eligibility amount_cad days start_local end_local product "
            "upper_amount_cad minutes limit_minutes tax terms source_url currency season "
            "verification_status unit_limit_status window_type effective_date expiration_date", self.locations,
        )
        free = table(clean, "free_parking", OFFER_COLUMNS + " type", self.locations)
        rule_rows = table(
            clean,
            "parking_restrictions",
            "restriction_id location_id restriction days start_local end_local all_day requires_day_check", self.locations,
        )
        self.offers = table(
            clean,
            "conditional_offers",
            OFFER_COLUMNS + " conditions source_url verification_status", self.locations,
        )
        self.board = table(
            historical,
            "park_board_2027",
            "schedule_id lot product approved_2027_cad effective_date source_url",
            self.locations,
        )
        self.stations = table(
            clean,
            "stanley_park_stations",
            "station_id location_id latitude longitude purchase_check day_pass_screen regular_car_check name notes source_url", self.locations,
        )
        self.leads = table(
            review,
            "research_leads",
            "lead_id topic place issue reported_terms use_for_ranking source_url cross_check latitude longitude location_id",
            self.locations,
        )
        reconcile(
            self.locations,
            self.meters,
            self.hours,
            rate_rows,
            rule_rows,
            free,
            self.offers,
        )
        self._index_tables(rate_rows, rule_rows, free)

    def _index_tables(self, rate_rows, rule_rows, free):
        self.rates = by_location(rate_rows)
        for key in self.locations:
            self.rates.setdefault(key, [])
        self.restrictions = by_location(rule_rows)
        self.restricted = set(self.restrictions)
        self.station_by_id = {row["station_id"]: row for row in self.stations}
        self.free_meters = {
            r["location_id"]
            for r in free
            if r["type"] == "meter_off_hours"
            and r["use_policy"] == "conditions_only"
            and r["amount_cad"] == "0.00"
        }
        self.features = {
            k: restrictions.attributes(t, self.hours[k], self.meters.get(k))
            for k, t in self.locations.items()
        }
        self.data_date = max(x["source_checked_on"] for x in self.locations.values())

    def _load_networks(self):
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
        self.road_date = osm["as_of"]
        self.route_sites = access_references(self.locations, osm)
        self.places = Places(city, osm, self.route_sites.values())
        self.base_map = city["map"]

    def _screened(self, key, site):
        if site["vehicle"] != "Any Vehicle" or site["access"] not in ("public", "limited_public"):
            return False
        if site["use_policy"] == "meter_estimate":
            meter = self.meters[key]
            return (
                meter["use_policy"] == "meter_estimate"
                and meter["ordinary_search"] == "TRUE"
                and meter["service_status"] == "In Service"
                and meter["vehicle_type"] == "Any Vehicle"
                and meter["overnight_shortlist"] == "TRUE"
                and not meter["full_sign_check"]
                and key not in self.restricted
            )
        return (site["use_policy"] == "manual_comparison"
                and site["rate_status"] == "public_short_stay_listed")

    def _station_access(self):
        for station in self.stations:
            if station["regular_car_check"] == "bus_area":
                continue
            if station["purchase_check"] in ("closure", "disputed"):
                continue
            snap = self.roads.snap(*coordinates(station), max_gap=self.roads.SNAP_LIMIT_M)
            if snap is not None:
                yield "easy-62", station, snap

    def _index_access(self):
        self.options = []
        self.snaps = {}
        for key, site in self.locations.items():
            if not self._screened(key, site):
                continue
            if key == "easy-62":
                self.options.extend(self._station_access())
                continue
            snap = self.site_snap(site)
            if snap is not None:
                self.options.append((key, None, snap))
        # Preserve screened inventory counts. Do not direct a driver to
        # another street for a meter intended for a specific block.
        self.unmatched_meters = frozenset(
            k
            for k, _, s in self.options
            if k in self.meters
            and street(hint(self.locations[k])) != self.roads.names[s.edge]
        )
        for o in self.offers:
            self.site_snap(self.locations[o["location_id"]])
        self.nearby = self._nearby_addresses()

    def _nearby_addresses(self):
        addresses = {}
        for k in self.snaps:
            t = self.route_sites[k]
            if k in self.meters or not any(c.isdigit() for c in t["address_label"]):
                nearby = self.places.nearby_address(
                    *coordinates(t),
                    street_hint=t["address_label"] if k in self.meters else "",
                )
                if nearby:
                    addresses[k] = nearby + ", Vancouver, BC"
        return addresses

    def _map_reports(self):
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
            yield t, y, x, self.roads.snap(y, x, max_gap=self.roads.SNAP_LIMIT_M)

    def _compute_price(self, key, stay, station_id):
        """Immutable snapshot per engine. Never hand cached nested lists to callers."""
        if restrictions.interval_conflicts(self.restrictions.get(key, ()), stay):
            return None
        if key in self.meters:
            if not meter_covers(stay, key in self.free_meters):
                return None
            return meter_quote(self.rates[key], stay)
        station = self.station_by_id.get(station_id)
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
