"""Build compact map cards from priced rows and separate community reports."""

from __future__ import annotations

from datetime import timedelta
from decimal import Decimal, ROUND_HALF_UP

from . import community
from .candidates import later_prices
from .results import annotate
from .clock import minute
from .pricing import tax_extra
from .geo import norm

MAX_PAID = 5
MAX_WAIVED = 2
MAX_TIPS = 5


def kilometres(metres):
    """Round for display only. Never rank or filter using this value."""
    km = Decimal(str(metres)) / 1000
    return float(km.quantize(Decimal("0.01"), ROUND_HALF_UP))


def address_key(row):
    # Compare blocks and addresses, not the meter identifiers. Named park
    # stations retain separate addresses even when they share a lot ID.
    return norm(row["address"].split(" · ")[-1])


def distinct(rows, limit):
    seen = set()
    for row in rows:
        key = address_key(row)
        if key in seen:
            continue
        seen.add(key)
        yield row
        if len(seen) == limit:
            break


def proximity(row):
    return (
        row["_range_m"],
        row["_distance"],
        row.get("location_id", ""),
        row.get("station_id") or "",
    )


def pick(bins, query):
    """Choose distinct locations from the full set of eligible stays."""

    def rank(row):
        price = row["estimated_total_cad"]
        if query.sort == "cheapest":
            return (price, *proximity(row))
        return (row["_range_m"], price, *proximity(row)[1:])

    paid = [
        r for r in bins["paid"]
        if r.get("estimated_total_cad") is not None and r["estimated_total_cad"] > 0
    ]
    waived = [
        r for r in bins["no_meter_fee"]
        if r.get("estimated_total_cad") == 0 and r.get("price_basis") == "off_hours_only"
    ]
    limit = query.limit
    paid = list(distinct(sorted(paid, key=rank), min(MAX_PAID, limit)))
    waived = list(distinct(sorted(waived, key=proximity), min(MAX_WAIVED, limit)))
    spots = sorted(paid + waived, key=rank)

    # An unknown amount can never be a bargain. Use distance alone if there
    # is no whole-stay estimate, and flag each result for price confirmation.
    if not spots:
        unpriced = bins["check_price"] + bins["event_rates"]
        spots = list(distinct(sorted(unpriced, key=proximity), min(MAX_PAID, limit)))
    tips = pick_tips(bins, spots, limit) if query.include_tips else []
    return spots, tips


def tip_order(row):
    # Operator terms and event rates take precedence over unverified reports.
    priority = 2
    if row.get("offer_id"):
        priority = 0
    elif row.get("event_rates"):
        priority = 1
    return priority, proximity(row)


def pick_tips(bins, spots, limit):
    # Prefer operator terms over an unverified report at the same address.
    tips = {}
    shown_events = {
        address_key(r) for r in spots
        if r.get("event_rates") and r.get("estimated_total_cad") is None
    }
    for group in ("event_rates", "conditional_free", "community_tips"):
        for row in sorted(bins[group], key=proximity):
            if group == "community_tips" and community.reddit_link(row):
                continue  # These have their own panel even when no meter is free.
            key = address_key(row)
            if key not in shown_events:
                tips.setdefault(key, row)
    return sorted(tips.values(), key=tip_order)[:min(MAX_TIPS, limit)]


def fields(row, keys):
    """Keep only the fields displayed by the page. Preserve numeric zeroes."""
    return {
        key: row[key]
        for key in keys.split()
        if row.get(key) not in (None, "", [])
    }


def base(row):
    return dict(
        **fields(row, "location_id station_id name address latitude longitude map_url source_url"),
        distance_km=kilometres(row["_range_m"]),
    )


def event_info(row):
    return [
        fields(rate, "amount_cad upper_amount_cad minutes product terms source_url")
        for rate in row.get("event_rates", [])
    ]


def tip(row):
    info = base(row)
    if row.get("offer_id"):
        info.update(
            type="offer",
            **fields(row, "eligibility conditions limit_minutes from until days valid_through"),
        )
    elif row.get("event_rates"):
        info.update(type="event", rates=event_info(row))
    else:
        info.update(type="report", **fields(row, "topic reported_terms review cross_check"))
    return info


def spot(row, stay, later, path):
    price = row["estimated_total_cad"]
    status = "confirm" if price is None else "waived" if price == 0 else "paid"
    result = dict(
        **base(row),
        status=status,
        estimated_total_cad=price,
        driving_km=kilometres(row["_distance"]),
        road_path=path,
        **fields(row, "kind operator lot_number side payment_zone event_sensitive"),
    )
    details = fields(row, "entrance nearby_address hours access_note")
    if row.get("access_confidence") == "review" and "access_note" not in details:
        details["access_note"] = "Check the entrance and street level before driving."
    if tax_extra(row):
        result["tax_extra"] = True
    if row.get("event_rates"):
        details["event_rates"] = event_info(row)
    if status == "confirm":
        details["reason"] = next(iter(row.get("warnings", [])), "Check the posted price.")
    elif status == "paid":
        details["charges"] = [
            fields(p, "from until amount_cad description hourly_cad limit_minutes")
            for p in row.get("breakdown", [])
        ]
        if row.get("discount"):
            result.update(discount=row["discount"], savings_cad=row.get("savings_cad") or 0)
            if row["discount"] == "Early bird" and details["charges"]:
                terms = details["charges"][0].get("description", "").partition(" · ")[2]
                if terms:
                    details["rate_note"] = terms
        # Keep the first later saving, verified for the same duration.
        if later:
            item = min(later, key=lambda a: a["arrive_at"])
            result["later"] = dict(
                **fields(item, "arrive_at leave_at estimated_total_cad savings_cad"),
                wait_minutes=minute(item["arrive_at"]) - stay.start,
            )
    result["details"] = details
    return result


def walk_info(walks, row, with_path=True):
    info = walks.describe(row, with_path)
    if "metres" in info:
        info["distance_km"] = kilometres(info.pop("metres"))
    return info


def reddit_tip(row, rate, walks):
    result = tip(row)
    result.update(type="reddit", topic=row["topic"], walk=walk_info(walks, row, False))
    if rate:
        # Never extract a dollar amount from a comment. The regular price
        # is separate from the report and is local to this exact stay.
        result["quote"] = dict(
            location_id=rate["location_id"],
            total_cad=rate["estimated_total_cad"],
            tax_extra=tax_extra(rate),
            event_sensitive=bool(rate.get("event_sensitive")),
            source_url=rate.get("source_url"),
        )
    return result


def build(inventory, query, routes, bins, delayed, selection=None):
    origin, road, drive, walks = routes.origin, routes.road, routes.drive, routes.walks
    stay = query.stay
    spots, tips = selection if selection is not None else pick(bins, query)
    destination = fields(origin, "latitude longitude label source nearby_address")
    if origin["source"] == "pin":
        destination["label"] = (
            "Near " + origin["nearby_address"].removesuffix(", Vancouver, BC")
            if origin.get("nearby_address")
            else road
        )
    departure = stay.arrival + timedelta(minutes=stay.duration)
    output = dict(
        destination=destination,
        arrival=stay.arrival.isoformat(timespec="minutes"),
        departure=departure.isoformat(timespec="minutes"),
        duration_minutes=stay.duration,
        currency="CAD",
        sort=query.sort,
        event_parking=stay.event == "event",
        distance_basis={"drive": "drive_from_pin", "walk": "walk_to_pin"}.get(
            query.sort, "straight_line_from_pin"
        ),
        options=[],
    )
    for row in spots:
        annotate(row, inventory.route_sites, routes)
        later = []
        if not query.plan and row["estimated_total_cad"]:
            later = later_prices(inventory, row, stay)
        path = drive.path(row["_snap"], row["_state"])
        option = spot(row, stay, later, path)
        option["walk"] = walk_info(walks, row)
        output["options"].append(option)
    reports = community.reports(bins, query, min(MAX_TIPS, query.limit))
    if reports:
        output["reddit"] = []
        for row, rate in reports:
            entry = reddit_tip(row, rate, walks)
            # An unrelated refund in the same building cannot substantiate
            # an unconfirmed shopper claim. Surface only checked matches.
            if row["topic"] == "reddit_checked" and stay.event != "event":
                waivers = [
                    fields(o, "eligibility conditions limit_minutes source_url")
                    for o in bins["conditional_free"]
                    if o["location_id"] == row["_related"]
                ]
                if waivers:
                    entry["offers"] = waivers
            output["reddit"].append(entry)
    if tips:
        output["tips"] = [tip(row) for row in tips]
    if delayed:
        output["free_later"] = fields(delayed, "arrival departure wait_minutes")
    return output
