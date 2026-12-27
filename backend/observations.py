"""Offline ingestion of authorized availability observations. Never use predictions as outcomes."""
from __future__ import annotations

from datetime import datetime, timezone
from collections import defaultdict
from pathlib import Path
import json
import re

from .clock import local, holidays

SCHEMA = 1
FIELDS = frozenset("""observation_id parking_location_id observed_at received_at source_type
source_identifier available_spaces total_capacity availability_status observation_confidence
verification_status expires_at""".split())
TRUSTED = ("operator", "sensor", "field_audit")
STATUSES = ("available", "partial", "full", "unknown")
IDENTIFIER = re.compile(r"[a-zA-Z0-9_~.-]{1,120}")


def instant(value):
    if not isinstance(value, str):
        raise ValueError("Expected an offset timestamp")
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        raise ValueError("Observation times must include their UTC offset")
    return parsed.astimezone(timezone.utc)


def validate(record: dict, locations, now=None):
    if not isinstance(record,dict) or set(record) - FIELDS:
        raise ValueError("Invalid observation schema")
    r = {k:record.get(k) for k in sorted(FIELDS)}
    for k in ("observation_id","parking_location_id","source_identifier"):
        if not isinstance(r[k],str) or not IDENTIFIER.fullmatch(r[k]):
            raise ValueError(f"Invalid {k}")
    if r["parking_location_id"] not in locations:
        raise ValueError("Unknown location")
    if r["source_type"] not in (*TRUSTED,"community"):
        raise ValueError("Only direct observations are accepted")
    status = r["availability_status"]
    if status not in STATUSES or r["verification_status"] not in ("verified","unverified","rejected"):
        raise ValueError("Invalid observation status")
    seen, received = instant(r["observed_at"]),instant(r["received_at"])
    if not seen <= received <= (now or datetime.now(timezone.utc)):
        raise ValueError("Observation or receipt time is invalid")
    if r["expires_at"] is not None and instant(r["expires_at"]) <= seen:
        raise ValueError("Expiry must follow observation")
    confidence = r["observation_confidence"]
    if confidence is not None and (type(confidence) not in (int,float) or not 0 <= confidence <= 1):
        raise ValueError("Invalid confidence")
    n,capacity = r["available_spaces"],r["total_capacity"]
    for x,min_value in ((n,0),(capacity,1)):
        if x is not None and (type(x) is not int or x < min_value):
            raise ValueError("Invalid space count")
    if n is not None and capacity is not None and n>capacity:
        raise ValueError("Available exceeds capacity")
    if n is not None and ((status=="full" and n) or (status in ("available","partial") and not n)
                          or (status=="partial" and n==capacity)):
        raise ValueError("Status contradicts counts")
    if status=="partial" and (n is None or capacity is None):
        raise ValueError("Partial occupancy needs both counts")
    return r


def read(path: Path, locations):
    seen = set()
    with path.open(encoding="utf-8") as lines:
        for i,line in enumerate(lines,1):
            if len(line)>8192:
                raise ValueError(f"Observation too large on line {i}")
            try:
                r = validate(json.loads(line), locations)
            except (ValueError,OverflowError,RecursionError) as exc:
                raise ValueError(f"Invalid observation at line {i}") from exc
            if r["observation_id"] in seen:
                raise ValueError(f"Repeated observation ID on line {i}")
            seen.add(r["observation_id"])
            yield r


def examples(records):
    """At most one verified outcome per site and five-minute UTC arrival window."""
    groups=defaultdict(list)
    for r in records:
        if (r["verification_status"]!="verified" or r["source_type"] not in TRUSTED
                or r["availability_status"]=="unknown"):
            continue
        minute=int(instant(r["observed_at"]).timestamp())//300*300
        groups[minute,r["parking_location_id"]].append(r)
    for (target,site),items in sorted(groups.items()):
        labels={int(r["availability_status"]!="full") for r in items}
        if len(labels)==1:
            yield dict(target=target, site=site, y=labels.pop(),
                       received=max(instant(r["received_at"]).timestamp() for r in items))


def temporal(target):
    """Calendar features known before target time. No sensor-derived input at prediction time."""
    import math
    dt = local(datetime.fromtimestamp(target,timezone.utc))
    cycles = ((dt.hour*60+dt.minute)/1440, dt.weekday()/7, (dt.month-1)/12)
    return [f(2*math.pi*x) for x in cycles for f in (math.sin,math.cos)] + [
        int(dt.weekday()>=5), int(dt.date() in holidays(dt.year))]


def partitions(rows):
    """Chronological train, selection and untouched test with receipt-time embargo."""
    times=sorted({r["target"] for r in rows})
    if len(times)<3:
        return [],[],[]
    a,b=times[int(.6*len(times))],times[int(.8*len(times))]
    return ([r for r in rows if r["target"]<a and r["received"]<a],
            [r for r in rows if a<=r["target"]<b and r["received"]<b],
            [r for r in rows if r["target"]>=b])


def readiness(parts):
    if any(len(p)<100 or min(sum(r["y"]==y for r in p) for y in (0,1))<20 for p in parts):
        return "Insufficient verified outcomes in both classes across chronological splits"
    if parts[-1][-1]["target"]-parts[0][0]["target"] < 28*86400:
        return "Less than four weeks of observations"
    return None
