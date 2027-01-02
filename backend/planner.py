"""Filter and rank the full candidate pool. Only expand details for one page."""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import timedelta

from . import events, ranking, shortlist
from .clock import VAN, local_now, minute
from .filters import qualifies
from .geo import SearchError, metres
from .integrity import coordinates
from .pricing import METER_END, cents, meter_covers, tax_extra
from .request import BUDGET_COUNT, VALUE_COUNT, SearchRequest, parse_stay
from .routing import Routes
from .walking import PACE_M_PER_MINUTE


def key_for(row):
    return row["location_id"] + ("~" + row["station_id"] if row.get("station_id") else "")


def quote_qualifies(row, attrs, walk_m, filters):
    amount = row["estimated_total_cad"]
    if amount == 0 and row.get("price_basis") != "off_hours_only":
        return False
    return qualifies(filters, attrs, walk_m, amount, tax_extra(row))


def candidate_for(row, attrs, routes, filters, action):
    if action == "closed":
        return None
    if action == "confirm":
        row = dict(row, _tax=None, estimated_total_cad=None, breakdown=[], discount=None,
                   warnings=["Event rates apply. Ask the operator for a full-stay quote."])
    point = coordinates(row)
    walk_m = routes.walks.measure(point)
    if not quote_qualifies(row, attrs, walk_m, filters):
        return None
    trip = routes.driver.route(row["_snap"]) if routes.driver else None
    extra = tax_extra(row)
    return dict(
        row=row, id=key_for(row), cost=row["estimated_total_cad"],
        straight=metres(point, routes.pin), walk_m=walk_m,
        walk=math.ceil(walk_m / PACE_M_PER_MINUTE) if walk_m is not None else None,
        drive=trip[0] if trip else None, driver_route=trip,
        drive_m=row["_distance"], range=row["_range_m"],
        availability=None, tax_extra=extra, limited_access=attrs["limited_access"],
        uncertain=extra or attrs["limited_access"] or attrs["access_uncertain"],
    )


def candidates(features, bins, routes, filters, current):
    rows = []
    for group in ("paid", "no_meter_fee", "check_price", "event_rates"):
        accepted = []
        for row in bins[group]:
            key = row["location_id"]
            candidate = candidate_for(row, features[key], routes, filters, events.action(current, key))
            if candidate:
                rows.append(candidate)
                accepted.append(candidate["row"])
        bins[group] = accepted
    # Offers stay separate from quotes and cannot override a temporary closure.
    bins["conditional_free"] = [r for r in bins["conditional_free"]
                                if not events.action(current,r["location_id"])]
    # A closed site must not return through a community shortcut.
    bins["community_tips"] = [r for r in bins["community_tips"]
                              if events.action(current, r.get("_related")) != "closed"]
    return rows


def boundary_offsets(boundary, stay):
    """Probe a changing arrival and both sides of a changing departure."""
    for day in (-1, 0, 1, 2):
        arrival = boundary + day * 1440 - stay.start
        departure = arrival - stay.duration
        for offset in (arrival, departure, departure + 1):
            if -60 <= offset <= 360:
                yield offset


def comparison_times(rates, stay, has_waiver):
    # Include both clock quarters and exact delays for a start such as 20:07.
    shifts = {-60, -30, -15, 0, 15, 30, 60, 120}
    shifts.update(range(15 - stay.start % 15, 361, 15))
    starts, ends = set(), set()
    for rate in rates:
        if rate["use_policy"] not in ("manual_comparison", "meter_estimate", "conditions_only"):
            continue
        if rate["start_local"]:
            starts.add(minute(rate["start_local"]))
        if rate.get("end_local"):
            ends.add(minute(rate["end_local"]))
    if has_waiver and stay.start < METER_END:
        starts.add(METER_END)
        shifts.add(METER_END - stay.start)
    for boundary in starts | ends:
        shifts.update(boundary_offsets(boundary, stay))
    return sorted(shifts), starts


def shifted_amount(inventory, candidate, stay, filters, calendar):
    row = candidate["row"]
    key = row["location_id"]
    quote = inventory.quote(key, stay, row.get("station_id"))
    if not quote or quote["estimated_total_cad"] is None:
        return None
    if tax_extra(quote) != candidate["tax_extra"]:
        return None
    if events.action(events.overlapping(calendar, stay), key):
        return None
    if not quote_qualifies(quote, inventory.features[key], candidate["walk_m"], filters):
        return None
    return quote["estimated_total_cad"]


def alternatives(inventory, candidate, request, calendar):
    """Reprice this exact site and station for the whole visit, including nulls."""
    stay = request.stay
    key = candidate["row"]["location_id"]
    waiver = key in inventory.free_meters
    shifts, starts = comparison_times(inventory.rates[key], stay, waiver)
    output = []
    now = local_now()
    for delta in shifts:
        dt = stay.arrival + timedelta(minutes=delta)
        if stay.arrival >= now and dt < now:
            continue
        stamp = dt.isoformat(timespec="minutes")
        try:
            alt = parse_stay(dict(arrival=stamp, duration_minutes=stay.duration, event=stay.event,
                                  holiday=stay.holiday_override if dt.date() == stay.day else None))
        except SearchError:
            continue
        # The original curve omits time-ineligible meters, but retains a null
        # for uncertain prices, closures and over-budget alternatives.
        if key in inventory.meters and not meter_covers(alt, waiver):
            continue
        amount = shifted_amount(inventory, candidate, alt, request.plan.filters, calendar)
        output.append(dict(arrival=stamp, offset=delta, total=amount,
                           boundary=alt.start in starts))
    return output


def saving_steps(candidate, curve):
    """Keep each new low for the same stay. Waiting longer for an equal
    or higher price never adds another recommendation."""
    cost = candidate["cost"]
    if cost is None or candidate["uncertain"] or candidate.get("tax_extra") or candidate.get("limited_access"):
        return []
    current = lowest = cents(str(cost))
    steps = []
    for p in sorted(curve, key=lambda point: point["offset"]):
        if p["offset"] <= 0 or p["total"] is None:
            continue
        amount = cents(str(p["total"]))
        if amount < 0 or amount >= lowest:
            continue
        lowest = amount
        steps.append(dict(arrive_at=p["arrival"][11:], arrival=p["arrival"],
                          wait_minutes=p["offset"], estimated_total_cad=p["total"],
                          savings_cad=(current - amount) / 100))
    return steps


def later_saving(candidate, curve):
    """Best later quote, retained for clients that show a single action."""
    steps = saving_steps(candidate, curve)
    return steps[-1] if steps else None


def cheaper_spots(candidate, pool):
    """Two useful alternatives at the original time across all results."""
    if not ranking.comparable(candidate):
        return []
    current = cents(str(candidate["cost"]))
    address = shortlist.address_key(candidate["row"])
    cheaper = [c for c in pool if c["id"] != candidate["id"] and ranking.comparable(c)
               and cents(str(c["cost"])) < current and c["walk_m"] is not None
               and shortlist.address_key(c["row"]) != address]
    if not cheaper:
        return []
    cheapest = min(cheaper, key=lambda c: (c["cost"], c["walk_m"], c["id"]))
    shortest = min(cheaper, key=lambda c: (c["walk_m"], c["cost"], c["id"]))
    choices = [cheapest]
    if shortest["walk"] < cheapest["walk"] and shortest["cost"] > cheapest["cost"]:
        choices.append(shortest)
    return [dict(id=c["id"], address=c["row"]["address"], walk_minutes=c["walk"],
                 estimated_total_cad=c["cost"], event_sensitive=bool(c["row"].get("event_sensitive")),
                 savings_cad=(current - cents(str(c["cost"]))) / 100) for c in choices]


def value_lineup(rows):
    """Keep the first eight places. Promote up to two other addresses by price.

    Do this once on the whole ordered list, before paging or focusing a pin.
    Promoted rows leave their former positions. No duplicates on Show more.
    """
    head, tail = rows[:VALUE_COUNT], rows[VALUE_COUNT:]
    seen = {shortlist.address_key(c["row"]) for c in head}
    ids = {c["id"] for c in head}
    picks = []
    for c in sorted(filter(ranking.comparable, tail), key=ranking.price_order):
        key = shortlist.address_key(c["row"])
        if key in seen or c["id"] in ids:
            continue
        picks.append(c)
        seen.add(key)
        ids.add(c["id"])
        if len(picks) == BUDGET_COUNT:
            break
    promoted = {c["id"] for c in picks}
    return head + picks + [c for c in tail if c["id"] not in promoted], promoted


def rate_reason(row, rates):
    """Short explanation from the priced stay and its tariff, never a post."""
    parts = row.get("breakdown", [])
    label = row.get("discount")
    if label == "Early bird":
        return "Your arrival and departure qualify for the early bird rate."
    if label in ("Day pass", "24-hour ticket"):
        return f"A {label.lower()} covers your stay."
    if label and row.get("savings_cad", 0):
        amount = f"${row['savings_cad']:.2f}".removesuffix(".00")
        return f"The price cap cuts {amount} off the regular charge."
    if len(parts) > 1:
        return "Your stay spans different rates. The total includes each time period."
    if not parts or not parts[0].get("rate_id"):
        return "Regular parking rate for your stay."
    part = parts[0]
    rate = next((r for r in rates if r.get("rate_id") == part["rate_id"]), {})
    kind = rate.get("product")
    if kind in ("flat", "evening_flat", "day_price"):
        which = {"evening_flat": "evening ", "day_price": "daytime "}.get(kind, "")
        return f"One flat {which}rate covers your stay."
    if kind == "duration" and part.get("billed_minutes"):
        return f"Your stay fits the {part['billed_minutes']}-minute rate."
    if kind == "first_hour":
        return ("Your stay fits the first-hour rate." if part.get("stay_minutes", 61) <= 60
                else "The first hour and extra time are billed separately.")
    unit = part.get("billing_unit_minutes")
    billed = part.get("billed_minutes")
    if kind in ("hourly", "per_interval") and unit and billed and rate.get("amount_cad"):
        amount = cents(str(rate["amount_cad"]))
        if billed % unit == 0 and (billed // unit) * amount == cents(str(row["estimated_total_cad"])):
            price = f"${amount / 100:.2f}".removesuffix(".00")
            if unit == 60:
                return f"{price} per hour · {billed // 60} hour{'s' if billed != 60 else ''} billed."
            return f"{price} per {unit} minutes · {billed} minutes billed."
    return "Regular parking rate for your stay."


def tip_distance(tip, walks, pin, site=None):
    """Use the parking entrance when known, or the report's mapped point."""
    point = site if site is not None else tip
    tip["walk"] = walks.describe(point, False)
    if "metres" in tip["walk"]:
        tip["walk"]["distance_km"] = shortlist.kilometres(tip["walk"]["metres"])
    tip["straight_line_m"] = round(metres(pin, coordinates(point)), 3)


def distinct_addresses(ordered, focus):
    """Keep every winner and the explicitly requested physical meter on its block."""
    keep = {c["id"] for c in ordered if c["badges"] or c["id"] == focus}
    seen = {shortlist.address_key(c["row"]) for c in ordered if c["id"] in keep}
    distinct = []
    for candidate in ordered:
        address = shortlist.address_key(candidate["row"])
        if address in seen and candidate["id"] not in keep:
            continue
        seen.add(address)
        distinct.append(candidate)
    return distinct


def page_offset(rows, plan, limit):
    if plan.focus:
        for index, candidate in enumerate(rows):
            if candidate["id"] == plan.focus:
                return index // limit * limit
    return plan.offset


@dataclass(frozen=True)
class Lineup:
    distinct: list
    page: list
    offset: int
    budget_ids: set
    colours: dict
    weights: dict
    winners: dict


def rank_and_page(rows, request):
    plan = request.plan
    ordered, weights, winners = ranking.rank(
        rows, plan.weights, request.sort, distance=True,
        profile=plan.profile, minutes_per_dollar=plan.minutes_per_dollar,
    )
    distinct = distinct_addresses(ordered, plan.focus)
    budget_ids = set()
    if request.sort == "value":
        distinct, budget_ids = value_lineup(distinct)
    start = page_offset(distinct, plan, request.limit)
    page = distinct[start:start + request.limit]
    return Lineup(distinct, page, start, budget_ids, ranking.bands(distinct), weights, winners)


def describe_delay(result, delayed, sites, walks):
    if delayed and delayed.get("examples") and result.get("free_later"):
        # Name the alternative meter. It may first become eligible later,
        # e.g. when the current minimum payment cannot be verified.
        example = delayed["examples"][0]
        key = example["location_id"]
        metres_walked = walks.measure(coordinates(sites[key]))
        result["free_later"].update(id=key, address=example["address"],
                                    walk_minutes=math.ceil(metres_walked / PACE_M_PER_MINUTE)
                                    if metres_walked is not None else None)


def option_details(option, candidate, attrs, lineup, routes, current):
    row = candidate["row"]
    option.update(
        id=candidate["id"], badges=candidate["badges"], budget_pick=candidate["id"] in lineup.budget_ids,
        utility=candidate["score"], colour=lineup.colours[candidate["cost"]],
        comparison=candidate.get("comparison"), needs_check=candidate["uncertain"],
        straight_line_m=round(candidate["straight"], 3), drive_m=round(candidate["drive_m"], 3),
        availability={"status": "unavailable", "probability": None}, **attrs,
    )
    if candidate["walk_m"] is not None:
        option["walk"]["metres"] = round(candidate["walk_m"], 3)
    if candidate["driver_route"]:
        option["driver_m"] = round(candidate["drive"], 3)
        option["driver_path"] = routes.driver.path(row["_snap"], candidate["driver_route"][1])
    option["details"].update(
        conditions=row.get("conditions"), warnings=row["warnings"],
        charges=[dict(part) for part in row.get("breakdown", [])],
        approach_street=row.get("approach_street"), gap_m=row["destination_snap_m"],
        access_point=row["access_point"], events=events.nearby(current, coordinates(row)),
    )


def page_details(result, inventory, request, routes, lineup, calendar, current):
    for candidate, option in zip(lineup.page, result["options"], strict=True):
        key = candidate["row"]["location_id"]
        attrs = inventory.features[key]
        option_details(option, candidate, attrs, lineup, routes, current)
        # Keep the reported size tied to the exact facility, even where two
        # entrances share an address. It never contributes to availability or rank.
        if attrs["private_site"]:
            capacity = inventory.locations[key].get("capacity_reported") or ""
            if capacity.isdecimal() and int(capacity) > 0:
                option["capacity_reported"] = int(capacity)
        curve = alternatives(inventory, candidate, request, calendar)
        option["alternatives"] = curve
        steps = saving_steps(candidate, curve)
        option["time_savings"] = steps
        if steps:
            option["later"] = steps[-1]
        option["cheaper_spots"] = cheaper_spots(candidate, lineup.distinct)


def describe_reports(result, inventory, rows, distinct, routes):
    walks, pin = routes.walks, routes.pin
    checks = {t["source_url"]: t.get("source_checked_on") for t in inventory.leads}
    for tip in result.get("reddit", []) + result.get("tips", []):
        if tip.get("source_url") in checks:
            tip["source_checked_on"] = checks[tip["source_url"]]
    # Only attach a quoted price to the exact, comparable facility. For a
    # matched quote use its parking entrance, not a nearby discussion pin.
    by_id = {c["id"]: c for c in rows if ranking.comparable(c)}
    displayed_ids = {c["id"] for c in distinct}
    for tip in result.get("tips", []):
        tip_distance(tip, walks, pin)
    for tip in result.get("reddit", []):
        quote = tip.get("quote")
        match = by_id.get(quote["location_id"]) if quote else None
        if match and match["cost"] == quote["total_cad"]:
            tip_distance(tip, walks, pin, match["row"])
            quote["rate_reason"] = rate_reason(match["row"], inventory.rates[match["id"]])
            if match["id"] in displayed_ids:
                quote["option_id"] = match["id"]
        else:
            tip_distance(tip, walks, pin)
            tip.pop("quote", None)
    if result.get("reddit"):
        result["reddit"].sort(key=lambda t: (
            t.get("quote", {}).get("total_cad", math.inf),
            t.get("walk", {}).get("minutes", math.inf), t["address"]))


def recommendations(distinct, winners):
    # Inventory keys are unique and station IDs are part of the key.
    by_id = {candidate["id"]: candidate for candidate in distinct}
    results = {}
    for label, key in winners.items():
        candidate = by_id[key]
        results[label] = dict(id=key, address=candidate["row"]["address"],
                              total=candidate["cost"], walk_minutes=candidate["walk"])
    return results


def heat_points(lineup):
    points = []
    for candidate in lineup.distinct:
        cost = candidate["cost"]
        if cost is None or candidate["uncertain"]:
            continue
        row = candidate["row"]
        points.append([row["latitude"], row["longitude"], cost, lineup.colours[cost],
                       row["area"], candidate["id"]])
    return points


def summarize(result, request, lineup, eligible_count, nearby_events):
    plan, stay = request.plan, request.stay
    heat = heat_points(lineup)
    result["value_policy"] = dict(
        profile=plan.profile,
        minutes_per_dollar=plan.minutes_per_dollar if plan.profile == "balanced" else None,
        short_walk=ranking.SHORT_WALK, long_walk=ranking.LONG_WALK, reference="shortest_walk",
    )
    departure = stay.arrival + timedelta(minutes=stay.duration)
    result.update(
        total=len(lineup.distinct), offset=lineup.offset, page_size=request.limit,
        priced=sum(c["cost"] is not None for c in lineup.distinct),
        eligible_records=eligible_count, supported=len(heat), weights=lineup.weights,
        drive_basis="from_driver_metres" if plan.driver else "excluded",
        recommendations=recommendations(lineup.distinct, lineup.winners),
        heat=heat, events=nearby_events, filters=plan.filters,
        arrival_epoch=int(stay.arrival.replace(tzinfo=VAN).timestamp()),
        departure_epoch=int(departure.replace(tzinfo=VAN).timestamp()),
        availability={"status": "unavailable", "probability": None},
    )


def build(inventory, request: SearchRequest, routes: Routes, bins, delayed, calendar):
    current = events.overlapping(calendar, request.stay)
    rows = candidates(inventory.features, bins, routes, request.plan.filters, current)
    lineup = rank_and_page(rows, request)
    _, tips = shortlist.pick(bins, request)
    selection = ([c["row"] for c in lineup.page], tips)
    result = shortlist.build(inventory, request, routes, bins, delayed, selection)
    describe_delay(result, delayed, inventory.route_sites, routes.walks)
    page_details(result, inventory, request, routes, lineup, calendar, current)
    describe_reports(result, inventory, rows, lineup.distinct, routes)
    summarize(result, request, lineup, len(rows), events.nearby(current, routes.pin))
    return result
