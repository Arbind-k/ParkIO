"""Price only the requested stay, using the most restrictive product policy.

Integer cents for all comparisons. Keep free benefits, event ranges and
unconfirmed community reports out of the ordinary-car price calculation.
"""

from __future__ import annotations

import re
from collections import defaultdict
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal
from functools import lru_cache

from .clock import GATES, Stay, hours_ok, matches, minute, valid

# The City export does not identify the generation of a pay station or
# guarantee a payment channel. These are review triggers, never price floors.
OLDER_STATION_MIN_CENTS = 100
NEWER_STATION_STEP_MIN = 5
METER_START = 9 * 60
METER_EVENING = 18 * 60
METER_END = 22 * 60
METER_WINDOWS = ((0, METER_START), (METER_START, METER_EVENING),
                 (METER_EVENING, METER_END), (METER_END, 1440))


def meter_covers(stay, has_waiver):
    """Without published off-hours terms a meter must fit the paid window."""
    return has_waiver or (stay.start >= METER_START and stay.end <= METER_END)


# Scope the hold to the conflicting export rows. A new tariff import should
# reconcile both the billing unit and the tax basis before lifting it.
CONFLICTS = {
    "a9113": (
        {"rate_6b21651f837c1aea", "rate_3406f61572fcfec9"},
        "https://www.advancedparking.com/advanced-parking-burrard-st-lot-9113/",
        "The operator lists hourly billing plus tax. The saved tariff lists half-hours and a different daily price. Confirm the total at the lot.",
    )
}


@lru_cache(maxsize=2048)
def cents(value):
    return int((Decimal(value) * 100).quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def cad(value):
    return value / 100 if value is not None else None


def charge(s, lo, hi, price, label, rate, **extra):
    return {
        "from": s.stamp(lo),
        "until": s.stamp(hi),
        "amount_cad": cad(price),
        "description": label,
        "rate_id": rate.get("rate_id"),
        "source_url": rate["source_url"],
        **extra,
    }


def total(parts, warnings, kind, **extra):
    price = sum(cents(str(p["amount_cad"])) for p in parts)
    return {
        "estimated_total_cad": cad(price),
        "price_basis": kind,
        "breakdown": parts,
        "warnings": list(dict.fromkeys(warnings)),
        **extra,
    }


def meter_band(rate, start, end):
    if start in (0, METER_END):
        return (
            rate["product"] == "meter_off_hours"
            and rate["use_policy"] == "conditions_only"
            and rate["eligibility"] == "public_if_legal"
            and rate["start_local"] and minute(rate["start_local"]) == METER_END
            and rate["end_local"] and minute(rate["end_local"]) == METER_START
            and rate["amount_cad"] and cents(rate["amount_cad"]) == 0
        )
    return (
        rate["product"] == "hourly"
        and rate["use_policy"] == "meter_estimate"
        and rate["eligibility"] == "public"
        and rate["start_local"] and minute(rate["start_local"]) == start
        and rate["end_local"] and minute(rate["end_local"]) == end
    )


def meter_intervals(stay):
    """Intersect the stay with each window on the arrival day and the next."""
    for day in range(2):
        for start, end in METER_WINDOWS:
            lo = max(stay.start, start + day * 1440)
            hi = min(stay.end, end + day * 1440)
            if lo < hi:
                yield day, start, end, lo, hi


def meter_charges(stay, spans):
    # Round the running total so splitting an hour never adds an extra cent.
    parts = []
    cent_minutes = 0
    rounded = 0
    for lo, hi, rate, hourly_cents, limit in spans:
        minutes = hi - lo
        cent_minutes += minutes * hourly_cents
        amount = (cent_minutes + 30) // 60 - rounded
        rounded += amount
        label = "Off-hours meter waiver"
        if hourly_cents:
            label = f"{minutes} min at ${hourly_cents / 100:.2f}/h"
        parts.append(charge(
            stay, lo, hi, amount, label, rate,
            hourly_cad=cad(hourly_cents), limit_minutes=limit, stay_minutes=minutes,
        ))
    return parts


def meter_schedule(rates, stay):
    schedule = []
    for rate in rates:
        if rate["use_policy"] != "meter_estimate" or rate["product"] != "hourly":
            continue
        if not rate["amount_cad"] or not matches(rate["days"], stay) or not valid(rate, stay.day):
            continue
        schedule.append({
            "from": rate["start_local"],
            "until": rate["end_local"],
            "hourly_cad": float(rate["amount_cad"]),
            "limit_minutes": int(rate["limit_minutes"]) if rate["limit_minutes"] else None,
        })
    return sorted(schedule, key=lambda row: row["from"])


def meter_estimate(rates, s: Stay, enforce=True):
    """Raw time-weighted arithmetic for audit. Use meter_quote for public results."""
    spans = []
    paid = []
    warnings = []
    for day, start, end, lo, hi in meter_intervals(s):
        rows = [
            rate for rate in rates
            if matches(rate["days"], s, day)
            and valid(rate, s.date_at(day))
            and meter_band(rate, start, end)
        ]
        if len(rows) != 1 or not rows[0]["amount_cad"]:
            return None
        rate = rows[0]
        if start in (0, METER_END):
            # Merge the same overnight waiver across midnight.
            if spans and spans[-1][2]["rate_id"] == rate["rate_id"]:
                lo = spans.pop()[0]
            spans.append((lo, hi, rate, 0, None))
            continue

        hourly_cents = cents(rate["amount_cad"])
        if hourly_cents <= 0:
            return None
        limit = int(rate["limit_minutes"]) if rate["limit_minutes"] else None
        if enforce and limit and hi - lo > limit:
            return None
        if enforce and not limit and rate["unit_limit_status"] != "no_limit_in_export":
            return None
        paid.append((hi - lo, limit))
        spans.append((lo, hi, rate, hourly_cents, limit))

    if not spans:
        return None
    if len(paid) > 1:
        # A rate change never extends the first posted stay limit.
        first_limit = paid[0][1]
        if enforce and first_limit and sum(minutes for minutes, _ in paid) > first_limit:
            return None
        warnings.append(
            "Rate changes during the stay. Verify the continuous parking limit before paying."
        )
    if any(hourly_cents == 0 for _, _, _, hourly_cents, _ in spans):
        warnings.append(
            f"No standard meter charge from {s.stamp(METER_END)} to {s.stamp(METER_START)} "
            "only where parking remains permitted. Check overnight signs."
        )
    warnings.append("Check the payment zone, posted limits and temporary restrictions.")
    basis = "meter_estimate" if paid else "off_hours_only"
    return total(meter_charges(s, spans), warnings, basis, schedule=meter_schedule(rates, s))


def meter_quote(rates, stay: Stay):
    """Withhold a small or very short payment when the actual minimum is unknown.

    Combine contiguous rates at 18:00 before checking. A waiver separates
    two payments, so a morning charge cannot conceal a tiny evening charge.
    The raw cent values never enter a public quote that needs confirmation.
    """
    quote = meter_estimate(rates, stay)
    if not quote or quote["price_basis"] == "off_hours_only":
        return quote
    sessions = []
    new_session = True
    for part in quote["breakdown"]:
        if not part["hourly_cad"]:
            new_session = True
            continue
        if new_session:
            sessions.append([0, 0])
            new_session = False
        duration = part["stay_minutes"]
        sessions[-1][0] += duration
        sessions[-1][1] += duration * cents(str(part["hourly_cad"]))
    review = any(
        duration < NEWER_STATION_STEP_MIN or units < 60 * OLDER_STATION_MIN_CENTS
        for duration, units in sessions
    )
    quote["meter_payment"] = dict(
        paid_minutes=sum(n for n, _ in sessions),
        checkout_verified=False,
        needs_confirmation=review,
        older_station_minimum_cad=cad(OLDER_STATION_MIN_CENTS),
        newer_station_step_minutes=NEWER_STATION_STEP_MIN,
    )
    if review:
        quote.update(estimated_total_cad=None, price_basis="meter_minimum_unconfirmed")
        for part in quote["breakdown"]:
            if part["hourly_cad"]:
                part["amount_cad"] = None
        quote["warnings"].insert(
            0, "A minimum payment may apply. Check the app or machine before parking."
        )
    else:
        quote["warnings"].append(
            "Estimated by the minute. Check the final amount and time increments before paying."
        )
    return quote


def started_units(minutes: int, unit: int) -> int:
    """Bill the last started unit even when just one minute is used."""
    if minutes < 0 or unit <= 0:
        raise ValueError("Invalid billing interval")
    return (minutes + unit - 1) // unit


def benefit(offer, s, hours):
    """Only return offers whose stated conditions could cover the whole visit."""
    if (
        offer["use_policy"] != "conditions_only"
        or not offer["amount_cad"]
        or cents(offer["amount_cad"]) != 0
    ):
        return False
    if not valid(offer, s.day) or not valid(offer, s.date_at((s.end - 1) // 1440)):
        return False
    if not matches(offer["days"], s) or not hours_ok(offer["location_id"], hours, s):
        return False
    if offer["limit_minutes"] and s.duration > int(offer["limit_minutes"]):
        return False
    if offer["start_local"] and s.start < minute(offer["start_local"]):
        return False
    if offer["end_local"] and s.end > minute(offer["end_local"]):
        return False
    if s.end > 1440 and offer["location_id"] != "hotel-van":
        return False
    return True


def brief_rate(r):
    return {
        k: r[k]
        for k in (
            "product",
            "days",
            "start_local",
            "end_local",
            "terms",
            "eligibility",
            "tax",
            "source_url",
            "rate_id",
        )
    } | {
        "amount_cad": float(r["amount_cad"]) if r["amount_cad"] else None,
        "upper_amount_cad": float(r["upper_amount_cad"])
        if r["upper_amount_cad"]
        else None,
        "minutes": int(r["minutes"]) if r["minutes"] else None,
    }


def park_estimate(rates, station, s, board):
    if (
        not station
        or station["purchase_check"] == "closure"
        or station["regular_car_check"] == "bus_area"
    ):
        return None
    if s.start < 360 or s.end > 1380:
        return None
    winter = s.day.month not in range(4, 10)
    if s.day.year == 2026:
        applicable = {
            r["product"]: r
            for r in rates
            if r["use_policy"] == "manual_comparison"
            and r["product"] in ("hourly", "day_pass")
            and valid(r, s.day)
            and r["season"].startswith("Oct" if winter else "Apr")
        }
    elif s.day.year == 2027:
        applicable = {}
        for r in board:
            if (
                r["lot"] != "62"
                or not r["product"].startswith("Oct" if winter else "Apr")
                or not valid(r, s.day)
            ):
                continue
            key = "hourly" if "hourly" in r["product"].lower() else "day_pass"
            applicable[key] = dict(
                r, amount_cad=r["approved_2027_cad"], rate_id=r["schedule_id"]
            )
    else:
        return None
    if "hourly" not in applicable or "day_pass" not in applicable:
        return None
    hourly = applicable["hourly"]
    day = applicable["day_pass"]
    hr = cents(hourly["amount_cad"])
    full = cents(day["amount_cad"])
    # The park lists hour and day tickets. A partly used hour still needs
    # a ticket. Never extend the parking window beyond the closing time.
    hours = started_units(s.duration, 60)
    price = hr * hours
    eligible = (
        station["day_pass_screen"] == "candidate_only"
        and station["purchase_check"] == "day_candidate"
    )
    offer = eligible and full <= price
    warning = [
        station["notes"],
        "Paid 06:00–23:00. No overnight stay. Buy a day pass before changing park lots.",
    ]
    if s.day.year == 2027:
        warning.append("Approved 2027 schedule. Confirm implementation at the machine.")
    if not eligible:
        warning.append(
            "Day pass excluded at this machine. Use a confirmed day-ticket location for a longer visit."
        )
    if station["purchase_check"] == "disputed":
        return None
    part = charge(
        s,
        s.start,
        s.end,
        full if offer else price,
        "Stanley Park day pass" if offer else f"Stanley Park at ${hr / 100:.2f}/h",
        day if offer else hourly,
        hourly_cad=cad(hr),
        day_pass_cad=cad(full) if eligible else None,
        stay_minutes=s.duration,
        billed_minutes=None if offer else 60 * hours,
        billing_unit_minutes=None if offer else 60,
    )
    return total(
        [part],
        warning,
        "manual_comparison",
        discount="Day pass" if offer else None,
        savings_cad=cad(max(0, price - full) if offer else 0),
    )


def windows(r, s):
    """Yield candidate local tariff bands, including the prior night's start."""
    a, b = r["start_local"], r["end_local"]
    if not a and r["product"] in ("evening_cap", "evening_flat", "evening_hourly"):
        return
    if not a and not b:
        if (
            r["days"] in ("unspecified", "daily")
            and valid(r, s.day)
            and valid(r, s.date_at((s.end - 1) // 1440))
        ):
            yield s.start, s.end
            return
    if a and b and a == b:
        return
    if (
        not b
        and r["product"] in ("flat", "evening_flat")
        and not (a and r["location_id"] == "i143")
    ):
        return
    lo = minute(a) if a else 0
    hi = minute(b) if b else 1440
    if hi < lo:
        hi += 1440
    for d in (-1, 0, 1):
        x = lo + d * 1440
        y = hi + d * 1440
        if x >= s.end or y <= s.start:
            continue
        if not matches(r["days"], s, d) or not valid(r, s.date_at(d)):
            continue
        if not valid(r, s.date_at((min(s.end, y) - 1) // 1440)):
            continue
        yield max(x, s.start), min(y, s.end)


def early_ok(r, s):
    if not (r["start_local"] and r["end_local"]) or r["days"] == "unspecified":
        return False
    if not matches(r["days"], s) or not valid(r, s.day):
        return False
    if not minute(r["start_local"]) <= s.start < minute(r["end_local"]):
        return False
    end = re.search(r"(?:[Ee]xit by|ends) (\d{2}:\d{2})", r["terms"])
    return bool(end) and s.end <= minute(end.group(1))


CAPS = {"day_cap", "day_price", "evening_cap", "overnight_cap", "four_hour_cap"}
UNITS = {"per_interval", "hourly", "first_hour", "additional_interval", "duration"}
FLATS = {"flat", "evening_flat"}


def choose(rows):
    """Most specific day and time match wins. Conflicting prices remain unranked."""
    if not rows:
        return None
    if len(rows) == 1:
        return rows[0]

    def priority(r):
        return (
            int(r["days"] not in ("unspecified", "daily")),
            int(bool(r["start_local"])) + int(bool(r["end_local"])),
        )

    best = max(map(priority, rows))
    top = [r for r in rows if priority(r) == best]
    if len({(r["amount_cad"], r["minutes"]) for r in top}) > 1:
        return None
    return top[0]


def segment(active, n):
    """Charge for a single uninterrupted billing window. A cap is never a base rate."""
    # Distinct duration steps are alternatives. A conflict at the same
    # specificity must not fall through to a cheaper default product.
    by_unit = defaultdict(list)
    for r in active:
        product = r["product"]
        key = "flat" if product in FLATS else product
        by_unit[key, r["minutes"] if product == "duration" else ""].append(r)
    groups = defaultdict(list)
    for rows in by_unit.values():
        r = choose(rows)
        if r is None:
            return None
        groups[r["product"]].append(r)
    active = [r for rows in groups.values() for r in rows]
    flat = choose(groups["evening_flat"] + groups["flat"])
    if flat:
        return cents(flat["amount_cad"]), flat, "Flat fee", 0
    first = choose(groups["first_hour"])
    extra = choose(groups["additional_interval"])
    candidates = []
    if extra and not int(extra["minutes"] or "0") > 0:
        return None
    if first and (n <= 60 or extra):
        units = started_units(max(0, n - 60), int(extra["minutes"])) if extra else 0
        amount = cents(first["amount_cad"]) + (
            units * cents(extra["amount_cad"]) if extra else 0
        )
        desc = "First hour" + (
            f" plus {units} × {extra['minutes']} min" if units else ""
        )
        candidates.append((amount, first, desc))
    per = choose(groups["per_interval"]) or choose(groups["hourly"])
    if per and per["minutes"] and int(per["minutes"]) > 0:
        block = int(per["minutes"])
        count = started_units(n, block)
        candidates.append(
            (
                count * cents(per["amount_cad"]),
                per,
                f"{count} × {block} min at ${per['amount_cad']}",
            )
        )
    steps = [
        r for r in groups["duration"] if r["minutes"] and n <= int(r["minutes"]) <= 720
    ]
    if steps:
        rate = min(steps, key=lambda r: int(r["minutes"]))
        candidates.append(
            (cents(rate["amount_cad"]), rate, f"Up to {rate['minutes']} min")
        )
    # A separately offered day price may be purchased for the day window.
    day = choose(groups["day_price"])
    if day and day["end_local"]:
        candidates.append((cents(day["amount_cad"]), day, "Day price"))
    if not candidates:
        return None
    price, r, desc = min(candidates, key=lambda t: t[0])
    caps = [
        c
        for c in active
        if c["product"] in CAPS and (c["product"] != "four_hour_cap" or n <= 240)
    ]
    cap = min(caps, key=lambda a: cents(a["amount_cad"]), default=None)
    if cap and cents(cap["amount_cad"]) < price:
        limit = cents(cap["amount_cad"])
        return (
            limit,
            cap,
            cap["product"].replace("_", " ").capitalize() + " applied",
            price - limit,
        )
    return price, r, desc, 0


def billing_details(rate, active, minutes):
    """Explain the selected purchase separately from the occupied time."""
    product = rate["product"]
    step = int(rate["minutes"] or 0)
    billed = None
    if product in ("per_interval", "hourly") and step:
        billed = started_units(minutes, step) * step
    elif product == "first_hour":
        extra = choose([r for r in active if r["product"] == "additional_interval"])
        billed = 60
        if minutes > 60 and extra:
            step = int(extra["minutes"])
            billed += started_units(minutes - 60, step) * step
        else:
            step = 60
    elif product == "duration":
        billed = step
    return dict(
        stay_minutes=minutes,
        billed_minutes=billed,
        billing_unit_minutes=step if billed else None,
    )


def continuous_units(intervals, bands):
    """A changing maximum alone does not require buying another base ticket.

    An identical unit product must cover the entire merged span. Keep separate
    rates, flats, coverage gaps and any cheaper capped calculation intact.
    """
    starting = defaultdict(list)
    for lo, _, rate in bands:
        starting[lo].append(rate)
    groups = []
    for lo, hi, active in intervals:
        base = [r for r in active if r["product"] in UNITS]
        if any(r["product"] in FLATS for r in active):
            base = []
        elif any(r["product"] == "per_interval" for r in base):
            # segment() uses the explicit interval ahead of an hourly fallback.
            base = [r for r in base if r["product"] != "hourly"]
        starts = any(rate in base for rate in starting[lo])
        if not base or starts or not groups or base != groups[-1][0]:
            groups.append((base, []))
        groups[-1][1].append((lo, hi, active))
    merged = []
    for base, group in groups:
        if base and len(group) > 1:
            lo, hi = group[0][0], group[-1][1]
            whole = segment(base, hi - lo)
            split = [segment(rows, end - start) for start, end, rows in group]
            if whole and all(split) and whole[0] <= sum(q[0] for q in split):
                merged.append((lo, hi, base))
                continue
        merged.extend(group)
    return merged


def apply_daily_caps(public, s, intervals, parts):
    """Limit charges once per explicit tariff day, never fill a missing base rate.

    Only the daily_cap product with matching clocks defines a reset here.
    Keep both the original line and the cap ID when reducing a line.
    """
    caps = [
        r
        for r in public
        if r["product"] == "daily_cap"
        and r["start_local"]
        and r["start_local"] == r["end_local"]
    ]
    if not caps:
        return 0
    used = {}
    savings = 0
    for (lo, hi, _), part in zip(intervals, parts):
        rules = []
        for r in caps:
            reset = minute(r["start_local"])
            d = (lo - reset) // 1440
            if not matches(r["days"], s, d) or not valid(r, s.date_at(d)):
                continue
            if hi > reset + 1440 * (d + 1) or not valid(r, s.date_at((hi - 1) // 1440)):
                return None
            rules.append(r)
        if not rules:
            continue
        r = choose(rules)
        if r is None or len({x["start_local"] for x in rules}) > 1:
            return None
        reset = minute(r["start_local"])
        key = (lo - reset) // 1440, reset
        amount = cents(str(part["amount_cad"]))
        remaining = cents(r["amount_cad"]) - used.get(key, 0)
        if remaining < 0:
            return None
        paid = min(amount, remaining)
        used[key] = used.get(key, 0) + paid
        if paid < amount:
            savings += amount - paid
            part.update(
                uncapped_cad=cad(amount),
                amount_cad=cad(paid),
                cap_rate_id=r["rate_id"],
                description=part["description"] + " (daily cap applied)",
            )
    return savings


def site_rates(key, rates, s, board):
    """Apply published exceptions before interpreting the ordinary products."""
    if key.startswith("easy-63") and s.day.year >= 2027:
        return None
    if key == "precise-dennys-on-davie" and s.duration > 240:
        return None
    if key != "easy-65" or s.day.year < 2027:
        return rates
    # Keep distinct future charges and source IDs for the stated Board period.
    if s.day.year > 2027:
        return None
    future = {
        "hourly": "Hourly",
        "day_cap": "Weekend and holiday day",
        "evening_flat": "Evening",
    }
    prices = {
        r["product"]: r for r in board if r["lot"] == "65" and valid(r, s.day)
    }
    if not set(future.values()).issubset(prices):
        return None
    updated = []
    for rate in rates:
        replacement = prices.get(future.get(rate["product"]))
        if replacement:
            rate = dict(rate, amount_cad=replacement["approved_2027_cad"],
                        rate_id=replacement["schedule_id"], source_url=replacement["source_url"])
        updated.append(rate)
    return updated


def event_products(rates, s):
    return [
        brief_rate(r)
        for r in rates
        if r["product"].startswith("event")
        and r["use_policy"] != "hold"
        and valid(r, s.day)
    ]


def has_event_terms(site, rates, s):
    return (
        # An unpublished or disputed event price still blocks a regular quote.
        any(
            (
                x["product"].startswith("event")
                or x["days"] == "non-event days"
                or "event" in x["terms"].lower()
            )
            and valid(x, s.day)
            for x in rates
        )
        or "event" in site["conditions"].lower()
    )


def public_rates(rates):
    return [
        r
        for r in rates
        if r["use_policy"] == "manual_comparison"
        and r["eligibility"] in ("public", "limited_public")
        and r["verification_status"] in ("Verified", "Partially verified")
        and r["amount_cad"]
        and cents(r["amount_cad"]) > 0
        and not r["upper_amount_cad"]
    ]


def tax_treatment(public):
    """The export describes tax across eligible products, before time filtering."""
    codes = {r["tax"] for r in public}
    if "extra" in codes:
        return "extra"
    if "check" in codes:
        return "check"
    return None


def tax_extra(quote):
    return quote.get("_tax") == "extra"


def facility_warnings(site, hours, s, public, event_sensitive, tax):
    key = site["location_id"]
    warnings = [
        "Compare the posted price and gate hours before entering. This is a planning estimate."
    ]
    if event_sensitive:
        warnings.append(
            "Regular rates only. Event pricing can replace them. Check the posted tariff for your visit."
        )
    if tax == "extra":
        warnings.append("Tax is extra.")
    elif tax == "check":
        warnings.append("Check taxes and fees.")
    if key == "easy-65" and s.day.year >= 2027:
        warnings.append("Approved Board fees. Check on-site implementation.")
    if any(r["days"] == "unspecified" for r in public):
        warnings.append(
            "Some eligible days are unspecified. Confirm the rate applies today."
        )
    if not site["hours_or_gate"] or (
        key not in GATES and hours.get("hours_basis") != "listed_access"
    ):
        warnings.append("Gate hours need confirmation.")
    if any(
        r["product"] in ("evening_flat", "evening_hourly", "evening_weekend_hourly")
        and not r["start_local"]
        for r in public
    ):
        warnings.append(
            "Unspecified evening switch time. Verify the charge before parking."
        )
        if (s.end > 1080 or s.start < 360) and not any(
            r["product"] == "evening_flat"
            and r["start_local"]
            and r["end_local"]
            and matches(r["days"], s)
            for r in public
        ):
            return None
    return warnings


def tariff_bands(public, s):
    """Clip recurring windows to the stay, preserving export order."""
    bands = []
    for r in public:
        if r["product"] not in CAPS | UNITS | FLATS:
            continue
        if r["product"] == "duration" and int(r["minutes"] or 0) > 720:
            continue
        if r["product"] == "flat" and not r["start_local"] and not r["end_local"]:
            continue
        if (
            r["product"] == "hourly"
            and not r["start_local"]
            and r["end_local"]
            and minute(r["end_local"]) <= 360
        ):
            continue
        if r["window_type"] == "same_clock_check":
            continue
        if r["product"] == "four_hour_cap" and s.duration > 240:
            return None
        for lo, hi in windows(r, s):
            bands.append((lo, hi, r))
    return bands


def tightest_ceiling(active):
    # A higher cap expiring cannot restart the lower cap or the base ticket.
    ceilings = [r for r in active if r["product"] in CAPS - {"day_price"}]
    if len(ceilings) < 2 or len({r["product"] for r in ceilings}) != len(ceilings):
        return active
    tightest = min(ceilings, key=lambda r: cents(r["amount_cad"]))
    return [r for r in active if r not in ceilings or r is tightest]


def billing_intervals(bands, s, warnings):
    # Start and end events avoid rescanning all bands for each interval.
    # Band order breaks ties, including which source ID appears in a quote.
    starts, ends = defaultdict(list), defaultdict(list)
    for index, (lo, hi, rate) in enumerate(bands):
        starts[lo].append(index)
        ends[hi].append(index)
    boundaries = sorted({s.start, s.end, *starts, *ends})
    intervals = []
    live = set()
    for lo, hi in zip(boundaries, boundaries[1:]):
        # Windows are half-open. A band starting and ending at midnight
        # contributes a boundary, but must never become billable.
        live.update(starts[lo])
        live.difference_update(ends[lo])
        active = tightest_ceiling([bands[i][2] for i in sorted(live)])
        restarted = any(bands[i][2] in active for i in starts[lo])
        if intervals and intervals[-1][2] == active and not restarted:
            intervals[-1] = (intervals[-1][0], hi, active)
        else:
            intervals.append((lo, hi, active))
    if len(intervals) > 1:
        continuous = continuous_units(intervals, bands)
        if len(continuous) < len(intervals):
            warnings.append(
                "Assumes one continuous purchase across a change in the maximum charge. Check at the lot."
            )
        intervals = continuous
    return intervals


@dataclass
class Bill:
    parts: list
    savings_cents: int
    discounts: list


def bill_intervals(public, s, intervals, warnings):
    parts = []
    savings = 0
    discounts = []
    for lo, hi, active in intervals:
        billed = segment(active, hi - lo)
        if not billed:
            # An eligible early bird can stand alone. Never retain a partial fee.
            return Bill([], 0, [])
        amount, r, desc, saved = billed
        if saved:
            discounts.append(desc)
        savings += saved
        parts.append(
            charge(s, lo, hi, amount, desc, r, **billing_details(r, active, hi - lo))
        )
    adjustments = apply_daily_caps(public, s, intervals, parts)
    if adjustments is None:
        return None
    if adjustments:
        savings += adjustments
        discounts.append("Daily maximum")
        warnings.append(
            "Assumes the published daily cap resets at its listed start. Confirm at the lot."
        )
    return Bill(parts, savings, discounts)


def best_pass(public, s, bill):
    parts = bill.parts
    cost = sum(cents(str(x["amount_cad"])) for x in parts) if parts else None
    options = []
    for r in public:
        if r["product"] == "early_bird" and early_ok(r, s):
            options.append((cents(r["amount_cad"]), r, "Early bird"))
        if (
            r["product"] == "duration"
            and int(r["minutes"] or 0) == 1440
            and valid(r, s.day)
            and valid(r, s.date_at((s.end - 1) // 1440))
            and matches(r["days"], s)
            and (not r["start_local"] or s.start >= minute(r["start_local"]))
            and (not r["end_local"] or s.end <= minute(r["end_local"]))
        ):
            options.append((cents(r["amount_cad"]), r, "24-hour ticket"))
    if not options:
        return bill
    amount, rate, label = min(options, key=lambda option: option[0])
    # The snapshot allows a standalone early bird, but a 24-hour ticket
    # may only improve a known, complete interval quote.
    if cost is None and label != "Early bird":
        return bill
    if cost is not None and amount >= cost:
        return bill
    part = charge(s, s.start, s.end, amount, label + " · " + rate["terms"], rate,
                  **billing_details(rate, [rate], s.duration))
    return Bill([part], cost - amount if cost is not None else 0, [label])


def facility_result(key, public, s, bill, warnings, event_rates, event_sensitive, tax):
    parts = bill.parts
    if not parts:
        return None
    if key in CONFLICTS:
        ids, url, reason = CONFLICTS[key]
        if any(r["rate_id"] in ids for r in public):
            return dict(
                estimated_total_cad=None,
                price_basis="conflicting_rates",
                breakdown=[],
                warnings=[reason],
                source_url=url,
            )
    if len(parts) > 1:
        warnings.append(
            "Rates change during your stay. Each listed time band is priced separately. Confirm how the lot handles the change."
        )
    return total(
        parts,
        warnings,
        "manual_comparison",
        savings_cad=cad(bill.savings_cents),
        discount=", ".join(dict.fromkeys(bill.discounts)) or None,
        _tax=tax,
        event_rates=event_rates,
        event_sensitive=event_sensitive,
        tariffs=[
            brief_rate(r) for r in public if valid(r, s.day) and matches(r["days"], s)
        ],
    )


def facility_estimate(site, rates, hours, s, station=None, board=()):
    key = site["location_id"]
    if site["use_policy"] != "manual_comparison" or site["access"] not in (
        "public",
        "limited_public",
    ):
        return None
    if not 1 <= s.duration <= 1440 or not hours_ok(key, hours, s):
        return None
    if key == "easy-62":
        return park_estimate(rates, station, s, board)
    rates = site_rates(key, rates, s, board)
    if not rates:
        return None
    sensitive = has_event_terms(site, rates, s)
    if sensitive and s.event == "event":
        return None
    public = public_rates(rates)
    if not public:
        return None
    tax = tax_treatment(public)
    warnings = facility_warnings(site, hours, s, public, sensitive, tax)
    if warnings is None:
        return None
    bands = tariff_bands(public, s)
    if bands is None:
        return None
    intervals = billing_intervals(bands, s, warnings)
    bill = bill_intervals(public, s, intervals, warnings)
    if bill is None:
        return None
    bill = best_pass(public, s, bill)
    return facility_result(key, public, s, bill, warnings, event_products(rates, s), sensitive, tax)
