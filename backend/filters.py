"""Validate planner filters and apply them to current and shifted quotes."""

from decimal import Decimal

from .geo import SearchError
from .pricing import cents
from .walking import PACE_M_PER_MINUTE

FILTERS = {"budget", "under", "walk_minutes", "walk_metres", "type", "open_24h",
           "height_m", "card", "known_price"}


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
