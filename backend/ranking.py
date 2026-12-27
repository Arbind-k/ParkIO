"""Explainable utility scores over the full eligible set. No synthetic vacancy estimates."""
from __future__ import annotations

from decimal import Decimal
from math import isfinite

from .geo import SearchError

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


def compare(row, nearest):
    if (not nearest or row["cost"] is None or nearest["cost"] is None
            or row.get("tax_extra") != nearest.get("tax_extra")
            or row.get("limited_access") != nearest.get("limited_access")
            or row.get("uncertain") or nearest.get("uncertain")):
        return None
    delta = Decimal(str(nearest["cost"])) - Decimal(str(row["cost"]))
    minutes = (row["walk"] - nearest["walk"]
               if row.get("walk") is not None and nearest.get("walk") is not None else None)
    result = dict(reference_id=nearest["id"], reference_cost=nearest["cost"],
                  difference_cad=float(delta), extra_minutes=minutes)
    if delta > 0:
        phrase = f"Save ${delta:.2f} vs. the closest estimate"
        if minutes and minutes > 0:
            phrase = f"Walk {minutes} min more and save ${delta:.2f} vs. closest"
        result["explanation"] = phrase + "."
    return result


def rank(rows, requested, sort="value", *, distance=False):
    """Rows are private to one request. Keep unknown prices out of every award."""
    priced = [r for r in rows if r["cost"] is not None]
    unpriced = [r for r in rows if r["cost"] is None]
    effective = normalize(priced, requested)
    for row in rows:
        row["badges"] = []
        row["score"] = score(row, effective, distance=distance) if row["cost"] is not None else None
    # Known limits and prices are part of eligibility. Isolate weaker evidence
    # from badges, while still allowing an explicit price sort across estimates.
    supported = [r for r in priced if not r.get("uncertain")]
    near = lambda r: (r["straight"], r["cost"], r["id"])
    cheap = lambda r: (r["cost"], r["straight"], r["id"])
    value = lambda r: (bool(r.get("uncertain")), -r["score"], *cheap(r))
    winners = {}
    nearest = min(supported, key=near, default=None)
    for title, key in (("Best Value", value), ("Cheapest", cheap), ("Closest", near)):
        if supported:
            winner = min(supported, key=key)
            winner["badges"].append(title)
            winners[title] = winner["id"]
    for row in priced:
        row["comparison"] = compare(row, nearest)
    key = dict(value=value, nearest=near, cheapest=cheap,
               walk=lambda r: (r["walk_m"], *cheap(r)),
               drive=lambda r: (r["drive_m"], *cheap(r)))[sort]
    ordered = sorted(priced, key=key) + sorted(unpriced, key=lambda r: (r["range"], r["id"]))
    return ordered, effective, winners
