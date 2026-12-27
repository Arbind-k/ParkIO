"""Opt-in planner view. Reuse the original candidate, street and tariff engines."""
from __future__ import annotations

import math
from datetime import timedelta
from decimal import Decimal

from . import events, ranking, shortlist
from .clock import VAN, local_now, minute
from .geo import SearchError, metres
from .integrity import coordinates
from .pricing import cents
from .walking import PACE_M_PER_MINUTE

FILTERS = {"budget", "under", "walk_minutes", "walk_metres", "type", "open_24h",
           "height_m", "card", "known_price"}
SORTS = ("value", "nearest", "walk", "drive", "cheapest")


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
    offset = number(query.pop("offset", 0), 0, 100000, "offset", integer=True)
    focus = query.pop("focus", "")
    if not isinstance(focus, str) or len(focus)>150 or not focus.isascii():
        raise SearchError("Invalid selected parking ID.")
    driver = query.pop("driver", None)
    if driver is not None and (not isinstance(driver, dict) or set(driver) != {"latitude","longitude"}):
        raise SearchError("Provide both driver coordinates.")
    if query.setdefault("sort", "value") not in SORTS:
        raise SearchError("Unknown planner sort order.")
    query.setdefault("limit", 8)
    return dict(filters=filters, weights=weights, profile=profile, offset=offset, focus=focus, driver=driver)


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
    shifts = {-60,-30,-15,0,15,30,60,120}
    starts = {minute(r["start_local"]) for r in engine.rates[k]
              if r["start_local"] and r["use_policy"] in ("manual_comparison", "meter_estimate", "conditions_only")}
    for t in starts:
        for d in (-1,0,1):
            offset = t + d*1440 - stay.start
            if -60 <= offset <= 360:
                shifts.add(offset)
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
        price = engine._price(k, alt, station)
        amount = (price or {}).get("estimated_total_cad")
        if (amount is None or events.action(events.overlapping(engine.calendar, alt), k)
                or not qualifies(filters, engine.features[k], candidate["walk_m"], amount,
                                 "Tax is extra." in price["warnings"])):
            amount = None
        output.append(dict(arrival=stamp, offset=delta, total=amount,
                           boundary=alt.start in starts))
    return output


def build(engine, settings, bins, query, stay, origin, road, drive, annotate,
          delayed, walks, parse_stay):
    pin = coordinates(origin)
    current = events.overlapping(engine.calendar, stay)
    rows = candidates(engine, bins, pin, walks, settings, current)
    ordered, weights, winners = ranking.rank(rows, settings["weights"], query["sort"], distance=True)
    # Collapse repeated blocks for display, retaining distinct physical winners
    # if two IDs on the same block win different categories.
    distinct = []
    selected_keys = {shortlist.address_key(c["row"]) for c in ordered if c["badges"]}
    for c in ordered:
        address = shortlist.address_key(c["row"])
        if address in selected_keys and not c["badges"]:
            continue
        selected_keys.add(address)
        distinct.append(c)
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
    _, tips = shortlist.pick(bins, query)
    # Keep community leads separate from the filterable inventory.
    result = shortlist.build(bins, query, stay, origin, road, drive, annotate, lambda *_: [],
                             delayed, walks, selection=([c["row"] for c in page], tips))
    for c, o in zip(page, result["options"]):
        row = c["row"]
        attrs = engine.features[row["location_id"]]
        o.update(id=c["id"], badges=c["badges"], utility=c["score"], colour=colours[c["cost"]],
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
        if c["cost"] is not None and not c["uncertain"]:
            later = [p for p in curve if p["offset"]>0 and p["total"] is not None and p["total"]<c["cost"]]
            if later:
                best = min(later,key=lambda p:p["total"])
                o["later"] = dict(arrive_at=best["arrival"][11:], arrival=best["arrival"],
                                  wait_minutes=best["offset"], estimated_total_cad=best["total"],
                                  savings_cad=(cents(str(c["cost"]))-cents(str(best["total"])))/100)
    checks = {t["source_url"]: t.get("source_checked_on") for t in engine.leads}
    for tip in result.get("reddit", []) + result.get("tips", []):
        if tip.get("source_url") in checks:
            tip["source_checked_on"] = checks[tip["source_url"]]
    result.update(total=len(distinct), offset=start, priced=sum(c["cost"] is not None for c in distinct),
                  eligible_records=len(rows), supported=sum(bool(c["cost"] is not None
                  and not c["uncertain"]) for c in distinct), weights=weights,
                  drive_basis="from_driver_metres" if settings["driver"] else "excluded",
                  recommendations={label:dict(id=key, address=c["row"]["address"], total=c["cost"])
                                   for label,key in winners.items() for c in distinct if c["id"]==key},
                  heat=[[c["row"]["latitude"],c["row"]["longitude"],c["cost"],colours[c["cost"]],
                         c["row"]["area"],c["id"]] for c in distinct if c["cost"] is not None and not c["uncertain"]],
                  events=events.nearby(current,pin), filters=settings["filters"],
                  arrival_epoch=int(stay.arrival.replace(tzinfo=VAN).timestamp()),
                  departure_epoch=int((stay.arrival+timedelta(minutes=stay.duration)).replace(tzinfo=VAN).timestamp()),
                  availability={"status":"unavailable","probability":None})
    return result
