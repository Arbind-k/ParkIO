"""Compare two extracted projects with the same interpreter, fixtures and civil clock."""

import argparse
from datetime import datetime
import json
from pathlib import Path
from statistics import median
import subprocess
import sys
import tempfile
from time import perf_counter

ROOT = Path(__file__).resolve().parents[1]
NOW = datetime(2027, 1, 1, 12)
BASE = dict(address="Rogers Arena", arrival="2027-01-15T18:00",
            duration_minutes=120, radius_km=1.5)
PLAN = dict(BASE, view="planner")
# Unrounded distance from the arena to cov-280613 in the supplied export.
RADIUS_KM = 0.0625755240934641
EVENT = dict(venue="Rogers Arena", name="Fixture", source="https://example.org/game",
             start="2027-01-15T18:00", end="2027-01-15T19:00", updated="2027-01-02T00:00",
             closed_ids=["i1888"], event_rate_ids=["cov-280613"])


def fixtures():
    yield "default time", {"address": "Rogers Arena"}
    for view, sorts in (("", ["nearest", "cheapest"]),
                        ("compact", ["nearest", "cheapest", "walk", "drive"]),
                        ("planner", ["nearest", "cheapest", "walk", "drive", "value"])):
        query = dict(BASE, view=view) if view else BASE
        yield f"{view or 'full'} default", query
        for order in sorts:
            yield f"{view or 'full'} {order}", dict(query, sort=order, limit=3)
    for address in ("350 W Georgia St", "Canada Place", "BC Place", "Burrard & Robson",
                    "Stanley Park", "Vancouver Convention Centre", "Unknown Venue"):
        yield address, dict(PLAN, address=address)
    for name, change in [
        ("next page", {"offset": 10}), ("focus", {"focus": "cov-280613", "limit": 2}),
        ("driver", {"driver": {"latitude": 49.282, "longitude": -123.12}, "profile": "driving"}),
        ("no matches", {"radius_km": 0.01}), ("event", {"event": "event"}),
        ("budget", {"filters": {"budget": 2}}), ("under", {"filters": {"budget": 2, "under": True}}),
        ("private", {"filters": {"type": "private", "known_price": True}}),
        ("walk", {"filters": {"walk_minutes": 7, "walk_metres": 500}}),
        ("height", {"filters": {"height_m": 1.8, "type": "lot"}}),
        ("street", {"filters": {"type": "street", "card": True}, "include_tips": False}),
        ("unknown minimum", {"duration_minutes": 2}), ("late", {"arrival": "2027-01-15T21:53"}),
        ("midnight", {"arrival": "2026-12-31T23:55"}),
        ("holiday", {"arrival": "2026-12-25T11:00"}),
        ("clock change", {"arrival": "2026-03-08T01:55"}),
        ("park", {"address": "Stanley Park", "arrival": "2026-06-12T11:00", "duration_minutes": 360}),
        ("station", {"address": "Stanley Park", "focus": "easy-62~PP01", "radius_km": 3}),
        ("closing", {"arrival": "2027-12-31T23:00"}),
        ("bad sort", {"sort": "fastest"}), ("bad field", {"anything": 5}),
    ]:
        yield name, dict(PLAN, **change)
    for hour in (9, 18, 22):
        for delta in (-1, 0, 1):
            h, m = divmod(hour * 60 + delta, 60)
            stamp = f"2027-01-15T{h:02}:{m:02}"
            yield stamp, dict(BASE, arrival=stamp, duration_minutes=45, radius_km=2.7)
    yield "pin", dict(latitude=49.277919, longitude=-123.109019, view="planner")
    yield "outside", dict(lat=49, lon=-123)
    yield "bad body", []
    yield "event tables", dict(BASE, event="event", radius_km=5, limit=20)
    yield "offers", dict(BASE, address="189 Davie St", duration_minutes=45, limit=20)
    yield "early", dict(BASE, arrival="2027-01-15T07:30", duration_minutes=480, radius_km=4)
    yield "uncapped", dict(BASE, radius_km=0.75)
    yield "radius inclusive", dict(PLAN, radius_km=RADIUS_KM)
    yield "radius below", dict(PLAN, radius_km=RADIUS_KM - 1e-9)
    yield "delayed waiver", dict(PLAN, arrival="2027-01-15T21:58", filters={"budget": 0})
    yield "calendar closure", dict(PLAN, focus="cov-280613")
    yield "calendar before", dict(PLAN, arrival="2027-01-15T17:30", duration_minutes=30)
    yield "calendar end", dict(PLAN, arrival="2027-01-15T19:00")


def worker():
    # The worker runs in the selected project, even for an archive without tests.
    sys.path.insert(0, str(Path.cwd()))
    from backend import events
    from backend.search import Engine, SearchError
    from backend.server import encode, map_with_context
    for name, module in list(sys.modules.items()):
        if name.startswith("backend.") and hasattr(module, "local_now"):
            module.local_now = lambda: NOW
    start = perf_counter()
    engine = Engine()
    startup = perf_counter() - start
    engine.search(PLAN.copy())
    samples = []
    for _ in range(7):
        start = perf_counter()
        engine.search(PLAN.copy())
        samples.append(perf_counter() - start)
    print(json.dumps([round(startup * 1000, 2), round(median(samples) * 1000, 2)]))
    print(encode(engine.metadata()).decode())
    print(encode(map_with_context(engine)).decode())
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "events.json"
        path.write_text(json.dumps([EVENT]), encoding="utf-8")
        calendar = events.load(path, engine)
    for name, query in fixtures():
        engine.calendar = calendar if name.startswith("calendar ") else ()
        try:
            result = engine.compare_all(query) if name == "uncapped" else engine.search(query)
            result.pop("calculation_ms", None)
        except SearchError as exc:
            result = dict(status=exc.status, error=str(exc), suggestions=exc.choices)
        print(encode(result).decode())


def capture(path):
    if not (path / "backend/search.py").is_file():
        raise SystemExit(f"Missing backend/search.py in {path}")
    process = subprocess.run([sys.executable, "-I", "-B", str(Path(__file__).resolve()), "--worker"],
                             cwd=path, check=True, stdout=subprocess.PIPE)
    timing, *records = process.stdout.split(b"\n")
    print(f"{path} | Engine startup, ms and median of 7 warm planner searches, ms = {timing.decode()}")
    return records[:-1]


def difference(left, right, path="$"):
    if type(left) is not type(right):
        return f"{path} type {type(left).__name__} vs {type(right).__name__}"
    if isinstance(left, dict):
        if list(left) != list(right):
            return f"{path} keys {list(left)} vs {list(right)}"
        for key in left:
            diff = difference(left[key], right[key], f"{path}.{key}")
            if diff:
                return diff
    elif isinstance(left, list):
        for index, (a, b) in enumerate(zip(left, right)):
            diff = difference(a, b, f"{path}[{index}]")
            if diff:
                return diff
        if len(left) != len(right):
            return f"{path} length {len(left)} vs {len(right)}"
    elif repr(left) != repr(right):
        return f"{path} {left!r} vs {right!r}"


def compare(original, candidate):
    baseline = capture(original)
    changed = capture(candidate)
    cases = [("metadata", {}), ("map", {}), *fixtures()]
    failures = 0
    for (name, request), old, new in zip(cases, baseline, changed, strict=True):
        if old != new:
            failures += 1
            print(name, json.dumps(request), difference(json.loads(old), json.loads(new))
                  or "serialized bytes differ")
    print(f"{len(cases) - failures} matched, {failures} different")
    return int(bool(failures))


if __name__ == "__main__":
    if sys.argv[1:] == ["--worker"]:
        worker()
    else:
        parser = argparse.ArgumentParser(description=__doc__)
        parser.add_argument("original", type=Path)
        parser.add_argument("candidate", type=Path, nargs="?", default=ROOT)
        args = parser.parse_args()
        sys.exit(compare(args.original, args.candidate))
