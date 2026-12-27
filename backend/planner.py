"""Opt-in planner view. Reuse the original candidate, street and tariff engines."""
from __future__ import annotations

import math
from datetime import timedelta
from decimal import Decimal

from . import events, ranking, shortlist
from .clock import VAN, local_now, minute
from .geo import SearchError, metres
from .integrity import coordinates
from .pricing import METER_END, METER_START, cents
from .walking import PACE_M_PER_MINUTE

FILTERS = {"budget", "under", "walk_minutes", "walk_metres", "type", "open_24h",
           "height_m", "card", "known_price"}
SORTS = ("value", "cheapest", "nearest", "walk", "drive")
VALUE_COUNT = 8
BUDGET_COUNT = 2


def number(value, low, high, field, *, integer=False):
    if type(value) not in (int, float) or not low <= value <= high or integer and type(value) is not int:
        raise SearchError(f"Check {field}. Use a value between {low} and {high}.")
    return value


def validate_filters(filters):
    if not isinstance(filters, dict) or set(filters) - FILTERS:
        raise SearchError("Unsupported filter. EV, accessible and covered inventory needs verification.")
    for k in ("under", "open_24h", "card", "known_price"):
        if k in filters and type(filters[k]) is not bool:
            raise SearchError(f"{k} must be true or false.")
    if filters.get("type", "all") not in ("all", "street", "lot", "parkade", "private"):
        raise SearchError("Choose street, lot, parkade or a private site with public access.")
    if filters.get("under") and "budget" not in filters:
        raise SearchError("Enter a budget for an exclusive price limit.")
    if "budget" in filters:
        amount = number(filters["budget"], 0, 10000, "CAD budget")
        if Decimal(str(amount)).as_tuple().exponent < -2:
            raise SearchError("Use whole cents for your CAD budget.")
    for k, lo, hi in (("walk_minutes", 0, 300), ("walk_metres", 0, 20000), ("height_m", .1, 6)):
        if k in filters:
            number(filters[k], lo, hi, k, integer=k != "height_m")
    return filters


def parse(query):
    filters = validate_filters(query.pop("filters", {}))
    profile = query.pop("profile", "balanced")
    weights = ranking.weights(profile, query.pop("weights", None))
    tolerance = number(query.pop("minutes_per_dollar", ranking.DEFAULT_MINUTES_PER_DOLLAR),
                       1, 30, "extra minutes per dollar", integer=True)
    offset = number(query.pop("offset", 0), 0, 100000, "offset", integer=True)
    focus = query.pop("focus", "")
    if not isinstance(focus, str) or len(focus)>150 or not focus.isascii():
        raise SearchError("Invalid selected parking ID.")
    driver = query.pop("driver", None)
    if driver is not None and (not isinstance(driver, dict) or set(driver) != {"latitude","longitude"}):
        raise SearchError("Provide both driver coordinates.")
    if query.setdefault("sort", "value") not in SORTS:
        raise SearchError("Unknown planner sort order.")
    query.setdefault("limit", VALUE_COUNT + BUDGET_COUNT)
    return dict(filters=filters, weights=weights, profile=profile, offset=offset, focus=focus,
                driver=driver, minutes_per_dollar=tolerance)


def qualifies(f, attr, walk, amount, extra=False):
    if "budget" in f:
        if amount is None or extra:
            return False
        cost, ceiling = cents(str(amount)), cents(str(f["budget"]))
        if cost > ceiling or (f.get("under") and cost == ceiling):
            return False
    if amount is None and f.get("known_price"):
        return False
    for field, factor in (("walk_minutes", PACE_M_PER_MINUTE), ("walk_metres", 1)):
        if field in f and (walk is None or walk > factor * f[field]):
            return False
    kind = f.get("type", "all")
    if kind != "all" and not (kind == attr["parking_type"] or
                              kind == "private" and attr["private_site"] or
                              kind == "lot" and attr["parking_type"] == "parkade"):
        return False
    if f.get("open_24h") and not attr["open_24h"]:
        return False
    if f.get("card") and not attr["credit_card"]:
        return False
    if "height_m" in f and (not attr["clearance_m"] or f["height_m"] > attr["clearance_m"]):
        return False
    return True


def key_for(row):
    return row["location_id"] + ("~" + row["station_id"] if row.get("station_id") else "")


def candidates(engine, bins, pin, walks, settings, current):
    result = []
    for group in ("paid", "no_meter_fee", "check_price", "event_rates"):
        accepted = []
        for row in bins[group]:
            k = row["location_id"]
            action = events.action(current, k)
            if action == "closed":
                continue
            if action == "confirm":
                row = dict(row, estimated_total_cad=None, breakdown=[], discount=None,
                           warnings=["Event rates apply. Ask the operator for a full-stay quote."])
            amount = row["estimated_total_cad"]
            if amount == 0 and row.get("price_basis") != "off_hours_only":
                continue
            attrs = engine.features[k]
            point = coordinates(row)
            walk = walks.measure(point)
            extra = "Tax is extra." in row["warnings"]
            if not qualifies(settings["filters"], attrs, walk, amount, extra):
                continue
            trip = settings.get("tree")
            route = trip.route(row["_snap"]) if trip else None
            result.append(dict(row=row, id=key_for(row), cost=amount, straight=metres(point,pin),
                               walk=math.ceil(walk/PACE_M_PER_MINUTE) if walk is not None else None,
                               walk_m=walk, drive=route[0] if route else None, driver_route=route,
                               drive_m=row["_distance"], range=row["_range_m"],
                               availability=None, tax_extra=extra, limited_access=attrs["limited_access"],
                               uncertain=extra or attrs["limited_access"] or attrs["access_uncertain"]))
            accepted.append(row)
        bins[group] = accepted
    return result


def alternatives(engine, candidate, stay, filters, parse_stay):
    """Recheck a single site for the full stay. Preserve explicit missing prices."""
    row = candidate["row"]
    k, station = row["location_id"], row.get("station_id")
    # Include clock quarter-hours as well as exact delays. A start at
    # 20:07 can therefore suggest both 20:15 and 20:22, when priced.
    shifts = {-60, -30, -15, 0, 15, 30, 60, 120}
    shifts.update(range(15 - stay.start % 15, 361, 15))
    starts = {minute(r["start_local"]) for r in engine.rates[k]
              if r["start_local"] and r["use_policy"] in ("manual_comparison", "meter_estimate", "conditions_only")}
    # Offer the evening cutoff even when planning earlier in the day.
    # This only adds a candidate time. The quote below still checks the full
    # visit, next-day charges, events and active filters for this same site.
    if k in engine.free_meters and stay.start < METER_END:
        starts.add(METER_END)
        shifts.add(METER_END - stay.start)
    # Check irregular boundaries, including the first minute a moving
    # departure can cross one. Only actual full-stay quotes count below.
    ends = {minute(r["end_local"]) for r in engine.rates[k]
            if r.get("end_local") and r["use_policy"] in ("manual_comparison", "meter_estimate", "conditions_only")}
    for t in starts | ends:
        for d in (-1, 0, 1, 2):
            offset = t + d * 1440 - stay.start
            for change in (offset, offset - stay.duration, offset - stay.duration + 1):
                if -60 <= change <= 360:
                    shifts.add(change)
    output = []
    now = local_now()
    for delta in sorted(shifts):
        dt = stay.arrival + timedelta(minutes=delta)
        if stay.arrival >= now and dt < now:
            continue
        stamp = dt.isoformat(timespec="minutes")
        try:
            alt = parse_stay(dict(arrival=stamp, duration_minutes=stay.duration, event=stay.event,
                                  holiday=stay.holiday_override if dt.date()==stay.day else None))
        except SearchError:
            continue
        # Mirror the main search. A meter without a published waiver
        # cannot cross the paid window even if a raw estimate is present.
        if (k in getattr(engine, "meters", {}) and k not in engine.free_meters
                and (alt.start < METER_START or alt.end > METER_END)):
            continue
        price = engine._price(k, alt, station)
        amount = (price or {}).get("estimated_total_cad")
        if (amount is None or (amount == 0 and price.get("price_basis") != "off_hours_only")
                or ("Tax is extra." in price["warnings"]) != candidate["tax_extra"]
                or events.action(events.overlapping(engine.calendar, alt), k)
                or not qualifies(filters, engine.features[k], candidate["walk_m"], amount,
                                 "Tax is extra." in price["warnings"])):
            amount = None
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


def build(engine, settings, bins, query, stay, origin, road, drive, annotate,
          delayed, walks, parse_stay):
    pin = coordinates(origin)
    current = events.overlapping(engine.calendar, stay)
    rows = candidates(engine, bins, pin, walks, settings, current)
    tolerance = settings.get("minutes_per_dollar", ranking.DEFAULT_MINUTES_PER_DOLLAR)
    balanced = settings["profile"] == "balanced"
    ordered, weights, winners = ranking.rank(
        rows, settings["weights"], query["sort"], distance=True,
        profile=settings["profile"], minutes_per_dollar=tolerance,
    )
    # Collapse repeated blocks for display, retaining distinct physical winners
    # if two IDs on the same block win different categories.
    distinct = []
    # If two meters share a block, an explicit time comparison must
    # follow the requested meter even after that block changes rank.
    def keep(c):
        return c["badges"] or c["id"] == settings["focus"]

    selected_keys = {shortlist.address_key(c["row"]) for c in ordered if keep(c)}
    for c in ordered:
        address = shortlist.address_key(c["row"])
        if address in selected_keys and not keep(c):
            continue
        selected_keys.add(address)
        distinct.append(c)
    budget_ids = set()
    if query["sort"] == "value":
        distinct, budget_ids = value_lineup(distinct)
    colours = ranking.bands(distinct)
    start, count = settings["offset"], query["limit"]
    if settings["focus"]:
        for i, c in enumerate(distinct):
            if c["id"] == settings["focus"]:
                start = i // count * count
                break
    page = distinct[start:start+count]
    # Offers stay separate from quotes and cannot override a temporary closure.
    bins["conditional_free"] = [r for r in bins["conditional_free"]
                                if not events.action(current,r["location_id"])]
    # A closed site must not return through a community shortcut.
    bins["community_tips"] = [r for r in bins["community_tips"]
                              if events.action(current, r.get("_related")) != "closed"]
    _, tips = shortlist.pick(bins, query)
    # Keep community leads separate from the filterable inventory.
    result = shortlist.build(bins, query, stay, origin, road, drive, annotate, lambda *_: [],
                             delayed, walks, selection=([c["row"] for c in page], tips))
    if delayed and delayed.get("examples") and result.get("free_later"):
        # Name the alternative meter. It may first become eligible later,
        # e.g. when the current minimum payment cannot be verified.
        example = delayed["examples"][0]
        key = example["location_id"]
        metres_walked = walks.measure(coordinates(engine.route_sites[key]))
        result["free_later"].update(id=key, address=example["address"],
                                    walk_minutes=math.ceil(metres_walked / PACE_M_PER_MINUTE)
                                    if metres_walked is not None else None)
    for c, o in zip(page, result["options"]):
        row = c["row"]
        attrs = engine.features[row["location_id"]]
        o.update(id=c["id"], badges=c["badges"], budget_pick=c["id"] in budget_ids,
                 utility=c["score"], colour=colours[c["cost"]],
                 comparison=c.get("comparison"), needs_check=c["uncertain"],
                 straight_line_m=round(c["straight"],3), drive_m=round(c["drive_m"],3),
                 availability={"status":"unavailable","probability":None}, **attrs)
        if c["walk_m"] is not None:
            o["walk"]["metres"] = round(c["walk_m"],3)
        if c["driver_route"]:
            o["driver_m"] = round(c["drive"],3)
            o["driver_path"] = settings["tree"].path(row["_snap"], c["driver_route"][1])
        o["details"].update(conditions=row.get("conditions"), warnings=row["warnings"],
                            charges=[dict(p) for p in row.get("breakdown",[])],
                            approach_street=row.get("approach_street"),
                            gap_m=row["destination_snap_m"], access_point=row["access_point"],
                            events=events.nearby(current,coordinates(row)))
        curve = alternatives(engine, c, stay, settings["filters"], parse_stay)
        o["alternatives"] = curve
        steps = saving_steps(c, curve)
        o["time_savings"] = steps
        if steps:
            o["later"] = steps[-1]
        o["cheaper_spots"] = cheaper_spots(c, distinct)
    checks = {t["source_url"]: t.get("source_checked_on") for t in engine.leads}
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
            quote["rate_reason"] = rate_reason(match["row"], engine.rates[match["id"]])
            if match["id"] in displayed_ids:
                quote["option_id"] = match["id"]
        else:
            tip_distance(tip, walks, pin)
            tip.pop("quote", None)
    if result.get("reddit"):
        result["reddit"].sort(key=lambda t: (
            t.get("quote", {}).get("total_cad", math.inf),
            t.get("walk", {}).get("minutes", math.inf), t["address"]))
    result["value_policy"] = dict(profile=settings["profile"],
                                  minutes_per_dollar=tolerance if balanced else None,
                                  short_walk=ranking.SHORT_WALK, long_walk=ranking.LONG_WALK,
                                  reference="shortest_walk")
    result.update(total=len(distinct), offset=start, page_size=count,
                  priced=sum(c["cost"] is not None for c in distinct),
                  eligible_records=len(rows), supported=sum(bool(c["cost"] is not None
                  and not c["uncertain"]) for c in distinct), weights=weights,
                  drive_basis="from_driver_metres" if settings["driver"] else "excluded",
                  recommendations={label:dict(id=key, address=c["row"]["address"], total=c["cost"],
                                                   walk_minutes=c["walk"])
                                   for label,key in winners.items() for c in distinct if c["id"]==key},
                  heat=[[c["row"]["latitude"],c["row"]["longitude"],c["cost"],colours[c["cost"]],
                         c["row"]["area"],c["id"]] for c in distinct if c["cost"] is not None and not c["uncertain"]],
                  events=events.nearby(current,pin), filters=settings["filters"],
                  arrival_epoch=int(stay.arrival.replace(tzinfo=VAN).timestamp()),
                  departure_epoch=int((stay.arrival+timedelta(minutes=stay.duration)).replace(tzinfo=VAN).timestamp()),
                  availability={"status":"unavailable","probability":None})
    return result
