"""Collect request-local parking rows in inventory order, before ranking."""

from __future__ import annotations

from datetime import timedelta

from . import events
from .access import row_address, source_link
from .clock import hours_ok
from .integrity import coordinates
from .inventory import Inventory
from .filters import qualifies
from .pricing import METER_END, METER_EVENING, METER_START, benefit, event_products, tax_extra
from .request import SearchRequest, shifted_stay
from .routing import Routes

WAIT_SUGGESTION_MINUTES = 30
GROUPS = ("no_meter_fee", "paid", "check_price", "conditional_free", "community_tips", "event_rates")
PRICE_GROUP = {
    "off_hours_only": "no_meter_fee",
    "meter_minimum_unconfirmed": "check_price",
    "conflicting_rates": "check_price",
}


def later_waiver(stay, plan):
    wait = METER_END - stay.start
    if wait <= 0 or (not plan and wait > WAIT_SUGGESTION_MINUTES):
        return None
    if stay.duration > 1440 - METER_END + METER_START:
        return None
    return shifted_stay(stay, METER_END)


def later_prices(inventory, row, s):
    """Reprice a full visit at each later band change on the arrival date."""
    k = row["location_id"]
    current = row["estimated_total_cad"]
    if current is None or current <= 0 or k == "easy-62":
        return []
    starts = (
        {s.stamp(METER_EVENING), s.stamp(METER_END)}
        if k in inventory.meters
        else {r["start_local"] for r in row.get("tariffs", []) if r["start_local"]}
    )
    suggestions = []
    for clock in sorted(starts):
        hour, m = map(int, clock.split(":"))
        shifted = shifted_stay(s, hour * 60 + m)
        if not shifted or (k in inventory.meters and k not in inventory.free_meters):
            continue
        estimate = inventory.quote(k, shifted, None)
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


def delay_suggestion(locations, s, shifted, future):
    if not future:
        return None
    blocks = {}
    for distance, key in sorted(future.values()):
        site = locations[key]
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


class Collector:
    def __init__(self, inventory: Inventory, request: SearchRequest, routes: Routes, calendar):
        self.inventory = inventory
        self.request = request
        self.routes = routes
        self.bins = {name: [] for name in GROUPS}
        self.seen = set()
        self.future = {}
        self.shifted = later_waiver(request.stay, request.plan)
        self.upcoming = events.overlapping(calendar, self.shifted) if request.plan and self.shifted else []

    def collect(self):
        self._parking()
        self._offers()
        if self.request.include_tips:
            self._reports()
        delayed = delay_suggestion(self.inventory.locations, self.request.stay, self.shifted, self.future)
        return self.bins, delayed

    def _add(self, group, row, snap, route):
        self.routes.attach(row, snap, route)
        self.bins[group].append(row)

    def _parking(self):
        inventory = self.inventory
        for key, station, snap in inventory.options:
            if key in inventory.unmatched_meters:
                continue
            point = coordinates(station or inventory.route_sites[key])
            route = self.routes.route_for(snap, point)
            if not route:
                continue
            if key in inventory.meters:
                price = self._meter(key, route[0])
            else:
                station_id = station["station_id"] if station else None
                price = inventory.quote(key, self.request.stay, station_id)
                if not price:
                    self._event_rate(key, snap, route)
            if price:
                group = PRICE_GROUP.get(price["price_basis"], "paid")
                self._add(group, {**inventory.describe(key, station), **price}, snap, route)

    def _meter(self, key, distance_m):
        site = self.inventory.locations[key]
        identity = (site["latitude"], site["longitude"], site["payment_zone"],
                    self.inventory.meters[key]["direction"])
        # A meter with no eligible price now can still be free at the cutoff.
        if self._eligible_later(key):
            self.future.setdefault(identity, (distance_m, key))
        quote = self.inventory.quote(key, self.request.stay, None)
        if not quote:
            return None
        duplicate = identity, quote["estimated_total_cad"]
        plan = self.request.plan
        if duplicate in self.seen and not (plan and plan.focus == key):
            return None
        self.seen.add(duplicate)
        return quote

    def _eligible_later(self, key):
        if not self.shifted or key not in self.inventory.free_meters:
            return False
        quote = self.inventory.quote(key, self.shifted, None)
        if not quote or quote["price_basis"] != "off_hours_only" or quote["estimated_total_cad"] != 0:
            return False
        plan = self.request.plan
        if not plan:
            return True
        attrs = self.inventory.features[key]
        if events.action(self.upcoming, key) or attrs["limited_access"] or attrs["access_uncertain"]:
            return False
        walk_m = self.routes.walks.measure(coordinates(self.inventory.route_sites[key]))
        return walk_m is not None and not tax_extra(quote) and qualifies(plan.filters, attrs, walk_m, 0)

    def _event_rate(self, key, snap, route):
        stay = self.request.stay
        if stay.event != "event" or not hours_ok(key, self.inventory.hours[key], stay):
            return
        products = event_products(self.inventory.rates[key], stay)
        if not products:
            return
        row = dict(self.inventory.describe(key), event_rates=products, estimated_total_cad=None,
                   warnings=["Event-specific pricing. Confirm the event and exact price with the operator."])
        self._add("event_rates", row, snap, route)

    def _offers(self):
        for terms in self.inventory.offers:
            key = terms["location_id"]
            if not benefit(terms, self.request.stay, self.inventory.hours[key]):
                continue
            snap = self.inventory.snaps[key]
            route = self.routes.route_for(snap, coordinates(self.inventory.route_sites[key]))
            if not route:
                continue
            offer = {
                **self.inventory.describe(key),
                "offer_id": terms["offer_id"],
                "eligibility": terms["eligibility"],
                "conditions": terms["conditions"],
                "limit_minutes": int(terms["limit_minutes"])
                if terms["limit_minutes"]
                else None,
                "from": terms["start_local"] or None,
                "until": terms["end_local"] or None,
                "days": terms["days"],
                "valid_through": terms["expiration_date"] or None,
                "estimated_total_cad": None,
                "if_qualified_cad": 0,
                "verification": terms["verification_status"],
                "source_url": terms["source_url"],
                "price_basis": "conditions_only",
                "warnings": [
                    "Only for eligible visitors. Confirm hours, purchase and validation requirements."
                ],
            }
            self._add("conditional_free", offer, snap, route)

    def _reports(self):
        compact = self.request.compact
        for report, y, x, snap in self.inventory.tip_points:
            if report.get("compact_only") and not compact:
                continue
            route = self.routes.route_for(snap, (y, x))
            if not route:
                continue
            related = self.inventory.locations.get(report["location_id"], {})
            label = (
                related.get("address_label") or report["place"].split("·")[-1].strip()
            )
            if label == "Stanley Park roads and lots":
                label = "Stanley Park, Aquarium entrance area"
            self._add(
                "community_tips",
                dict(
                    lead_id=report["lead_id"],
                    **({"_related": report["location_id"]} if compact else {}),
                    name=report["place"],
                    address=label + ", Vancouver, BC",
                    latitude=y,
                    longitude=x,
                    topic=report["topic"],
                    reported_terms=report["reported_terms"],
                    review=report["issue"],
                    source_url=report["source_url"],
                    cross_check=report["cross_check"] or None,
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
