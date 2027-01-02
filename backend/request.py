"""View-specific defaults and validation. Never edit the caller's request."""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime, timedelta

from . import ranking
from .clock import Stay, local, local_now, validate_interval
from .filters import number, validate_filters
from .geo import SearchError

DEFAULTS = {
    "duration_minutes": 120,
    "radius_km": 1.5,
    "limit": 5,
    "event": "unknown",
    "sort": "cheapest",
    "include_tips": True,
}
MAX_KM = 12
FIELDS = set(DEFAULTS) | {
    "address",
    "latitude",
    "longitude",
    "lat",
    "lon",
    "lng",
    "arrival",
    "holiday",
}


def check_number(n, lo, hi, label, integer=False):
    if (
        isinstance(n, bool)
        or not isinstance(n, (int, float))
        or not lo <= n <= hi
        or (integer and not isinstance(n, int))
    ):
        raise SearchError(
            f"{label} must be "
            + ("an integer " if integer else "a number ")
            + f"between {lo} and {hi}."
        )
    return n


def parse_stay(req):
    t = req.get("arrival")
    if t is None:
        dt = local_now()
    else:
        if (
            not isinstance(t, str)
            or len(t) > 38
            or not re.fullmatch(
                r"\d{4}-\d\d-\d\d[T ]\d\d:\d\d(?::\d\d(?:\.\d{1,6})?)?(?:Z|[+-](?:[01]\d|2[0-3]):[0-5]\d)?",
                t,
            )
        ):
            raise SearchError("Use ISO date and time, for example 2026-12-22T18:00.")
        try:
            dt = local(datetime.fromisoformat(t.replace("Z", "+00:00")))
        except (ValueError, OverflowError):
            raise SearchError("Invalid arrival date or time.") from None
    if dt.second or dt.microsecond:
        raise SearchError(
            "Use whole minutes for arrival. Nonzero seconds would change billing boundaries."
        )
    duration = check_number(req["duration_minutes"], 1, 1440, "duration_minutes", True)
    if (
        dt.year not in (2026, 2027)
        or (dt + timedelta(minutes=duration - 1)).year > 2027
    ):
        raise SearchError(
            "This snapshot supports arrivals and parking periods in 2026 and 2027."
        )
    try:
        validate_interval(dt, duration)
    except ValueError as error:
        raise SearchError(str(error)) from None
    if req["event"] not in ("unknown", "regular", "event"):
        raise SearchError("event must be unknown, regular or event.")
    if req.get("holiday") is not None and not isinstance(req["holiday"], bool):
        raise SearchError("holiday must be true or false.")
    return Stay(dt, duration, req["event"], req.get("holiday"))


def shifted_stay(s: Stay, at_minutes: int):
    """Validate a proposed later arrival using the same rules as a new query."""
    if not s.start < at_minutes < 1440:
        return None
    h, m = divmod(at_minutes, 60)
    try:
        return parse_stay(
            dict(
                arrival=s.arrival.replace(hour=h, minute=m).isoformat(
                    timespec="minutes"
                ),
                duration_minutes=s.duration,
                event=s.event,
                holiday=s.holiday_override,
            )
        )
    except SearchError:
        return None


@dataclass(frozen=True)
class Plan:
    filters: dict
    weights: dict
    profile: str
    offset: int
    focus: str
    driver: dict | None
    minutes_per_dollar: int


@dataclass(frozen=True)
class SearchRequest:
    destination: dict
    stay: Stay
    radius_km: float
    limit: int
    sort: str
    include_tips: bool
    compact: bool
    plan: Plan | None


SORTS = ("value", "cheapest", "nearest", "walk", "drive")
VALUE_COUNT = 8
BUDGET_COUNT = 2


def parse_plan(query):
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
    return Plan(filters=filters.copy(), weights=weights, profile=profile, offset=offset, focus=focus,
                driver=driver.copy() if driver else None, minutes_per_dollar=tolerance)


def parse_request(query, *, uncapped=False):
    if not isinstance(query, dict):
        raise SearchError("Expected a JSON object.")
    fields = query.copy()
    compact = not uncapped and fields.get("view") in ("compact", "planner")
    plan = None
    if compact:
        if fields.pop("view") == "planner":
            plan = parse_plan(fields)
        fields.setdefault("sort", "nearest")
    if set(fields) - FIELDS:
        raise SearchError("Unsupported search field.")
    q = {**DEFAULTS, **fields}
    limit = check_number(q["limit"], 1, 20, "limit", True)
    radius = check_number(q["radius_km"], 0.01, MAX_KM, "radius_km")
    if compact and not plan and q["sort"] not in ("nearest", "cheapest", "walk", "drive"):
        raise SearchError("Choose nearest, cheapest, walk or drive.")
    if not compact and q["sort"] not in ("cheapest", "nearest"):
        raise SearchError("sort must be cheapest or nearest.")
    if not isinstance(q["include_tips"], bool):
        raise SearchError("include_tips must be true or false.")
    destination = {key: q[key] for key in ("address", "latitude", "lat", "longitude", "lon", "lng")
                   if key in q}
    return SearchRequest(destination, parse_stay(q), radius, limit, q["sort"],
                         q["include_tips"], compact, plan)
