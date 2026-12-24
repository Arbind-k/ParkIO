"""Price only the requested stay, using the most restrictive product policy.

Integer cents for all comparisons. Keep free benefits, event ranges and
unconfirmed community reports out of the ordinary-car price calculation.
"""

from __future__ import annotations

import re
from collections import defaultdict
from decimal import ROUND_HALF_UP, Decimal

from .clock import GATES, Stay, hours_ok, matches, minute, valid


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


def meter_estimate(rates, s: Stay, enforce=True):
    """Prorate at 09:00, 18:00 and 22:00. Off-hours require an explicit waiver."""
    parts = []
    warnings = []
    paid = []
    spans = []
    for d in range(2):
        for a, b in [(0, 540), (540, 1080), (1080, 1320), (1320, 1440)]:
            lo = max(s.start, a + 1440 * d)
            hi = min(s.end, b + 1440 * d)
            if hi <= lo:
                continue
            night = a in (0, 1320)
            rows = [
                r
                for r in rates
                if matches(r["days"], s, d)
                and valid(r, s.date_at(d))
                and (
                    (
                        night
                        and r["product"] == "meter_off_hours"
                        and r["use_policy"] == "conditions_only"
                        and r["eligibility"] == "public_if_legal"
                        and r["start_local"] == "22:00"
                        and r["end_local"] == "09:00"
                        and r["amount_cad"]
                        and cents(r["amount_cad"]) == 0
                    )
                    or (
                        not night
                        and r["product"] == "hourly"
                        and r["use_policy"] == "meter_estimate"
                        and r["eligibility"] == "public"
                        and r["start_local"]
                        and minute(r["start_local"]) == a
                        and r["end_local"]
                        and minute(r["end_local"]) == b
                    )
                )
            ]
            if len(rows) != 1:
                return None
            r = rows[0]
            if not r["amount_cad"]:
                return None
            value = cents(r["amount_cad"])
            if night:
                if spans and spans[-1][2]["rate_id"] == r["rate_id"]:
                    spans[-1] = (spans[-1][0], hi, r, 0, None)
                else:
                    spans.append((lo, hi, r, 0, None))
                continue
            if value <= 0:
                return None
            limit = int(r["limit_minutes"]) if r["limit_minutes"] else None
            if enforce and (
                (limit and hi - lo > limit)
                or (not limit and r["unit_limit_status"] != "no_limit_in_export")
            ):
                return None
            paid.append((lo, hi, limit))
            spans.append((lo, hi, r, value, limit))
    if len(paid) > 1:
        warnings.append(
            "Rate changes during the stay. Verify the continuous parking limit before paying."
        )
        # Never use a rate change to extend a signed stay automatically.
        if enforce and paid[0][2] and sum(b - a for a, b, _ in paid) > paid[0][2]:
            return None
    if not spans:
        return None
    if any(x[3] == 0 for x in spans):
        warnings.append(
            "No standard meter charge from 22:00 to 09:00 only where parking remains permitted. Check overnight signs."
        )
    warnings.append(
        "Check posted limits, temporary restrictions and the exact payment zone. Payment rounding and app fees can vary."
    )
    charge_units = 0
    rounded = 0
    for lo, hi, r, value, limit in spans:
        charge_units += (hi - lo) * value
        amount = (charge_units + 30) // 60 - rounded
        rounded += amount
        label = (
            f"{hi - lo} min at ${value / 100:.2f}/h"
            if value
            else "Off-hours meter waiver"
        )
        parts.append(
            charge(
                s, lo, hi, amount, label, r, hourly_cad=cad(value), limit_minutes=limit
            )
        )
    schedule = [
        {
            "from": r["start_local"],
            "until": r["end_local"],
            "hourly_cad": float(r["amount_cad"]),
            "limit_minutes": int(r["limit_minutes"]) if r["limit_minutes"] else None,
        }
        for r in rates
        if r["use_policy"] == "meter_estimate"
        and r["product"] == "hourly"
        and r["amount_cad"]
        and matches(r["days"], s)
        and valid(r, s.day)
    ]
    schedule.sort(key=lambda x: x["from"])
    return total(
        parts,
        warnings,
        "meter_estimate" if paid else "off_hours_only",
        schedule=schedule,
    )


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
    price = (hr * s.duration + 30) // 60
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
    groups = defaultdict(list)
    for r in active:
        groups[r["product"]].append(r)
    flat = choose(groups["evening_flat"] + groups["flat"])
    if flat:
        return cents(flat["amount_cad"]), flat, "Flat fee", 0
    first = choose(groups["first_hour"])
    extra = choose(groups["additional_interval"])
    candidates = []
    if first and (n <= 60 or extra):
        units = (
            (max(0, n - 60) + int(extra["minutes"]) - 1) // int(extra["minutes"])
            if extra
            else 0
        )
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
        count = (n + block - 1) // block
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


def facility_estimate(site, rates, hours, s, station=None, board=()):
    key = site["location_id"]
    if site["use_policy"] != "manual_comparison" or site["access"] not in (
        "public",
        "limited_public",
    ):
        return None
    if not hours_ok(key, hours, s):
        return None
    if key == "easy-62":
        return park_estimate(rates, station, s, board)
    if key == "easy-65" and s.day.year >= 2027:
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

        def refresh(r):
            f = prices.get(future.get(r["product"]))
            if not f:
                return r
            return dict(
                r,
                amount_cad=f["approved_2027_cad"],
                rate_id=f["schedule_id"],
                source_url=f["source_url"],
            )

        rates = [refresh(r) for r in rates]
    if key.startswith("easy-63") and s.day.year >= 2027:
        return None
    if key == "precise-dennys-on-davie" and s.duration > 240:
        return None
    event_rates = [
        brief_rate(r)
        for r in rates
        if r["product"].startswith("event")
        and r["use_policy"] != "hold"
        and valid(r, s.day)
    ]
    event_sensitive = (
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
    if s.event == "event" and event_sensitive:
        return None
    public = [
        r
        for r in rates
        if r["use_policy"] == "manual_comparison"
        and r["eligibility"] in ("public", "limited_public")
        and r["verification_status"] in ("Verified", "Partially verified")
        and r["amount_cad"]
        and cents(r["amount_cad"]) > 0
        and not r["upper_amount_cad"]
    ]
    if not public:
        return None
    warnings = [
        "Compare the posted price and gate hours before entering. This is a planning estimate."
    ]
    if event_sensitive:
        warnings.append(
            "Regular rates only. Event pricing can replace them. Check the posted tariff for your visit."
        )
    if any(r["tax"] == "extra" for r in public):
        warnings.append("Tax is extra.")
    elif any(r["tax"] == "check" for r in public):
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

    bands = []
    cuts = {s.start, s.end}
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
            cuts.update((lo, hi))
    # Piecewise rates can change independently of a garage opening or closing.
    parts = []
    savings = 0
    discounts = []
    failure = False
    boundaries = sorted(cuts)
    for lo, hi in zip(boundaries, boundaries[1:]):
        active = [r for a, b, r in bands if a <= lo and hi <= b]
        billed = segment(active, hi - lo)
        if not billed:
            failure = True
            break
        amount, r, desc, saved = billed
        if saved:
            discounts.append(desc)
        savings += saved
        parts.append(charge(s, lo, hi, amount, desc, r))
    if failure:
        parts = []
        discounts = []
        savings = 0
    cost = sum(cents(str(x["amount_cad"])) for x in parts) if parts else None
    options = []
    for r in public:
        if r["product"] == "early_bird" and early_ok(r, s):
            options.append((cents(r["amount_cad"]), r, "Early bird"))
        if (
            r["product"] == "duration"
            and int(r["minutes"] or 0) == 1440
            and valid(r, s.day)
            and matches(r["days"], s)
        ):
            options.append((cents(r["amount_cad"]), r, "24-hour ticket"))
    # A pass may reduce a calculated fee. It never fills an unknown pricing gap.
    if options:
        amount, r, desc = min(options, key=lambda t: t[0])
        if (cost is not None and amount < cost) or (
            cost is None and desc == "Early bird"
        ):
            savings = cost - amount if cost is not None else 0
            discounts = [desc]
            parts = [charge(s, s.start, s.end, amount, desc + " · " + r["terms"], r)]
    if not parts:
        return None
    return total(
        parts,
        warnings,
        "manual_comparison",
        savings_cad=cad(savings),
        discount=", ".join(dict.fromkeys(discounts)) or None,
        event_rates=event_rates,
        event_sensitive=event_sensitive,
        tariffs=[
            brief_rate(r) for r in public if valid(r, s.day) and matches(r["days"], s)
        ],
    )
