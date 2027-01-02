"""Orchestrate a local parking search. Each request owns its route matches and rows."""

from functools import partial
from time import perf_counter

from . import BASE, planner, results, shortlist
from .candidates import Collector, delay_suggestion, later_prices
from .clock import local_now, offset_table
from .geo import SearchError
from .inventory import Inventory
from .request import DEFAULTS, parse_request, parse_stay, shifted_stay
from .routing import ORIGIN_LIMIT_M, Router


class Engine:
    def __init__(self, base=BASE):
        inventory = Inventory(base)
        self.inventory = inventory
        self.calendar = ()
        self.router = Router(inventory.places, inventory.roads, inventory.walking)
        self.origin = self.router.origin
        self.later_prices = partial(later_prices, inventory)
        self.delay_suggestion = partial(delay_suggestion, inventory.locations)
        # Preserve the public snapshot attributes for existing offline clients.
        self.base = inventory.base
        self.locations = inventory.locations
        self.meters = inventory.meters
        self.hours = inventory.hours
        self.rates = inventory.rates
        self.free_meters = inventory.free_meters
        self.restrictions = inventory.restrictions
        self.restricted = inventory.restricted
        self.offers = inventory.offers
        self.board = inventory.board
        self.stations = inventory.stations
        self.leads = inventory.leads
        self.features = inventory.features
        self.data_date = inventory.data_date
        self.roads = inventory.roads
        self.walking = inventory.walking
        self.road_date = inventory.road_date
        self.route_sites = inventory.route_sites
        self.places = inventory.places
        self.base_map = inventory.base_map
        self.options = inventory.options
        self.snaps = inventory.snaps
        self.unmatched_meters = inventory.unmatched_meters
        self.nearby = inventory.nearby
        self.tip_points = inventory.tip_points
        self.site_snap = inventory.site_snap
        self.describe = inventory.describe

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

    def search(self, query):
        return self._search(query, uncapped=False)

    def compare_all(self, query):
        """Offline validation only. The HTTP endpoint always enforces the row cap."""
        return self._search(query, uncapped=True)

    def _search(self, query, *, uncapped):
        started = perf_counter()
        request = parse_request(query, uncapped=uncapped)
        routes = self.router.prepare(request)
        calendar = self.calendar
        collector = Collector(self.inventory, request, routes, calendar)
        bins, delayed = collector.collect()

        if not request.compact:
            return results.build(self.inventory, request, routes, bins, delayed, uncapped=uncapped)
        if request.plan:
            result = planner.build(self.inventory, request, routes, bins, delayed, calendar)
        else:
            result = shortlist.build(self.inventory, request, routes, bins, delayed)
        result["calculation_ms"] = round((perf_counter() - started) * 1000, 2)
        return result
