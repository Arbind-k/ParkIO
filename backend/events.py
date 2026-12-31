"""Opt-in operator/venue calendar, loaded locally and never fetched by the server."""
from __future__ import annotations

import json
from datetime import datetime, timedelta
from urllib.parse import urlsplit

from .clock import local, validate_interval
from .geo import metres
from .integrity import coordinates


def _stamp(text):
    value = datetime.fromisoformat(text)
    if value.second or value.microsecond:
        raise ValueError("Use whole minutes for calendar times")
    value = local(value)
    validate_interval(value, 0)
    return value


def load(path, engine):
    if path.stat().st_size > 1_000_000:
        raise ValueError("Calendar too large")
    records = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(records, list) or len(records) > 500:
        raise ValueError("Use a calendar array with at most 500 records")
    result = []
    for record in records:
        if not isinstance(record, dict):
            raise ValueError("Invalid event record")
        for field in ("venue", "name", "start", "updated", "source"):
            if not isinstance(record.get(field), str) or not 1 <= len(record[field].strip()) <= 500:
                raise ValueError(f"Missing or invalid event {field}")
            record[field].encode("utf-8")  # Catch unpaired surrogates before serving search results.
        url = urlsplit(record["source"])
        if url.scheme != "https" or not url.hostname or url.username:
            raise ValueError("Calendar needs an HTTPS source")
        venue = engine.places.resolve(record["venue"])
        start = _stamp(record["start"])
        end = _stamp(record["end"]) if record.get("end") else None
        _stamp(record["updated"])
        if end and end <= start:
            raise ValueError("Invalid event end")
        entry = dict(name=record["name"], venue=venue["label"], point=coordinates(venue),
                     start=start, end=end, source=record["source"], updated=record["updated"])
        for field in ("closed_ids", "event_rate_ids"):
            values = record.get(field, [])
            if (not isinstance(values, list) or any(not isinstance(k, str) or k not in engine.locations
                                                   for k in values) or values and not end):
                raise ValueError("Location overrides need valid IDs and a confirmed end")
            entry[field] = frozenset(values)
        result.append(entry)
    return tuple(result)


def overlapping(events, stay):
    departure = stay.arrival + timedelta(minutes=stay.duration)
    return [e for e in events if e["start"] < departure and
            (e["end"] > stay.arrival if e["end"] else e["start"] >= stay.arrival)]


def nearby(events, pin, radius_m=1000):
    results = []
    for e in events:
        distance = metres(pin, e["point"])
        if distance <= radius_m:
            results.append(dict(name=e["name"], venue=e["venue"], source=e["source"],
                                updated=e["updated"], distance_m=round(distance),
                                start=e["start"].isoformat(timespec="minutes"),
                                end=e["end"].isoformat(timespec="minutes") if e["end"] else None))
    return sorted(results, key=lambda e: e["distance_m"])


def action(events, key):
    if any(key in e["closed_ids"] for e in events):
        return "closed"
    if any(key in e["event_rate_ids"] for e in events):
        return "confirm"
    return None
