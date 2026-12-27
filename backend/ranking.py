"""Explainable utility scores over the full eligible set. No synthetic vacancy estimates."""
from __future__ import annotations

from decimal import Decimal
from math import isfinite

from .geo import SearchError
from .walking import PACE_M_PER_MINUTE

# This is a user preference for an extra one-way walk, never a parking charge.
DEFAULT_MINUTES_PER_DOLLAR = 4
SHORT_WALK = 8
LONG_WALK = 15

FACTORS = ("cost", "walk", "availability", "drive")
PROFILES = {
    "balanced": (35, 25, 25, 15),
    "money": (70, 15, 10, 5),
    "walking": (15, 70, 10, 5),
    "driving": (15, 10, 5, 70),
}
# The score halves at these planning scales. No dependence on outlying quotes.
SCALES = {"cost": 6, "walk": 6, "drive": 10, "drive_metres": 1500}


def weights(profile, custom=None):
    if profile == "custom":
        if (not isinstance(custom, dict) or set(custom) != set(FACTORS)
                or any(type(v) not in (int, float) or not 0 <= v <= 100 for v in custom.values())):
            raise SearchError("Set each custom weight between 0 and 100.")
        return custom.copy()
    if not isinstance(profile, str) or profile not in PROFILES or custom is not None:
        raise SearchError("Select a ranking preference.")
    return dict(zip(FACTORS, PROFILES[profile]))


def normalize(rows, requested):
    present = [key for key in FACTORS if any(r.get(key) is not None for r in rows)]
    total = sum(requested[k] for k in present)
    if not total:
        requested = dict(zip(FACTORS, PROFILES["balanced"]))
        total = sum(requested[k] for k in present)
    return {k: requested[k] / total if total and k in present else 0 for k in FACTORS}


def score(row, effective, *, distance=False):
    value = 0.0
    for key, weight in effective.items():
        x = row.get(key)
        if x is None or not isfinite(x) or x < 0:
            continue
        if key == "availability":
            utility = x if x <= 1 else 0
        else:
            unit = SCALES["drive_metres" if distance and key == "drive" else key]
            utility = unit / (unit + x)
        value += weight * utility
    return value


def bands(rows):
    """Use midranks so ties never straddle a colour threshold."""
    from collections import Counter
    amounts = Counter(r["cost"] for r in rows if r["cost"] is not None and r["cost"] > 0)
    count = sum(amounts.values())
    colours = {None: "unknown", 0: "free"}
    index = 0
    for amount, n in sorted(amounts.items()):
        mid = (index + n / 2) / count
        colours[amount] = "low" if mid <= 1/3 else "high" if mid >= 2/3 else "mid"
        index += n
    return colours


def route_minutes(row):
    """Use the same street route as the walking directions, before display rounding."""
    if row.get("walk_m") is not None:
        return row["walk_m"] / PACE_M_PER_MINUTE
    return row.get("walk")


def walk_penalty(minutes, tolerance):
    """Continuous one-way walking cost. Only minutes above each threshold
    carry the higher weight, so crossing a threshold never creates a cliff.
    Use the entire walk to avoid resetting the penalty when a filter changes
    the shortest available route. This value is never added to the quote.
    """
    minutes = max(0, minutes)
    weighted = minutes + max(0, minutes - SHORT_WALK) + 2 * max(0, minutes - LONG_WALK)
    return weighted / tolerance


def price_order(row):
    """Break equal full-stay prices by actual walking distance, then proximity."""
    walk = route_minutes(row)
    return row["cost"], walk if walk is not None else float("inf"), row["straight"], row["id"]


def comparable(row):
    return (row.get("cost") is not None and not row.get("uncertain")
            and not row.get("tax_extra") and not row.get("limited_access"))


def compare(row, reference):
    """Compare full-stay totals with the shortest eligible, priced walk."""
    if (not reference or not comparable(row) or not comparable(reference)
            or row.get("walk") is None or reference.get("walk") is None):
        return None
    delta = Decimal(str(reference["cost"])) - Decimal(str(row["cost"]))
    minutes = row["walk"] - reference["walk"]
    result = dict(reference_id=reference["id"], reference_cost=reference["cost"],
                  reference_walk_minutes=reference["walk"], reference_basis="shortest_walk",
                  reference_address=reference.get("row", {}).get("address"),
                  difference_cad=float(delta), extra_minutes=minutes)
    if delta > 0:
        amount = f"${delta:.2f}".removesuffix(".00")
        if minutes > 0:
            unit = "minute" if minutes == 1 else "minutes"
            phrase = f"Save {amount} by walking {minutes} extra {unit}."
        else:
            phrase = f"Save {amount} with no extra walking time."
        result["explanation"] = phrase
    return result


def rank(rows, requested, sort="value", *, distance=False, profile=None,
         minutes_per_dollar=DEFAULT_MINUTES_PER_DOLLAR):
    """Rank the complete filtered set before grouping or pagination."""
    priced = [r for r in rows if r["cost"] is not None]
    unpriced = [r for r in rows if r["cost"] is None]
    supported = [r for r in priced if comparable(r)]
    measured = [r for r in supported if route_minutes(r) is not None]
    reference = min(measured, key=lambda r: (route_minutes(r), r["cost"], r["id"]), default=None)
    balanced = profile == "balanced" if profile is not None else requested == weights("balanced")
    # Keep the existing normalized factor contract. For Balanced the reported
    # weights describe the marginal trade-off in the first interval only.
    factors = (dict(cost=minutes_per_dollar, walk=1, drive=0, availability=0)
               if balanced else requested)
    effective = normalize(priced, factors)
    for row in rows:
        row["badges"] = []
        row["score"] = None
        row["comparison"] = compare(row, reference)
        if row["cost"] is None:
            continue
        if balanced:
            minutes = route_minutes(row)
            if minutes is None:
                continue
            equivalent = round(row["cost"] + walk_penalty(minutes, minutes_per_dollar), 10)
            # A monotone transform keeps utility in [0,1] without changing the order.
            row["score"] = SCALES["cost"] / (SCALES["cost"] + equivalent)
        else:
            row["score"] = score(row, effective, distance=distance)

    def near(r):
        return r["straight"], r["cost"], r["id"]

    def value(r):
        # An unavailable walk cannot look like a zero-minute walk. In Balanced
        # mode use the driver's road distance only as a tie-break.
        drive = r.get("drive") if balanced else None
        return (not comparable(r), r["score"] is None, -(r["score"] or 0),
                r["cost"], drive if drive is not None else float("inf"), *near(r))

    winners = {}
    for title, key in (("Best Value", value), ("Cheapest", price_order), ("Closest", near)):
        pool = measured if title == "Best Value" and balanced else supported
        if pool:
            winner = min(pool, key=key)
            winner["badges"].append(title)
            winners[title] = winner["id"]
    key = dict(value=value, nearest=near, cheapest=price_order,
               walk=lambda r: (r["walk_m"] if r["walk_m"] is not None else float("inf"), *price_order(r)),
               drive=lambda r: (r["drive_m"], *price_order(r)))[sort]
    ordered = sorted(priced, key=key) + sorted(unpriced, key=lambda r: (r["range"], r["id"]))
    return ordered, effective, winners
