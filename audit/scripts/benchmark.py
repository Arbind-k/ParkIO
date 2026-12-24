"""Bounded local client. Run from a ParkIO root. No remote targets or credentials."""

import concurrent.futures as cf
import cProfile
import gzip
import io
import json
import math
import os
import platform
import pstats
import signal
import statistics as st
import subprocess
import sys
import threading
import time
from http.client import HTTPConnection
from pathlib import Path

import psutil

sys.path.insert(0, str(Path.cwd()))
from backend import pricing, search
from backend.geo import RoadNetwork

out = Path(sys.argv[1])
out.mkdir(exist_ok=True, parents=True)
now = time.perf_counter
queries = [
    dict(
        address=p,
        arrival="2026-12-22T" + t,
        duration_minutes=mins,
        radius_km=km,
        limit=5,
    )
    for p, t, mins, km in [
        ("Rogers Arena", "10:00", 120, 1.5),
        ("Burrard & Robson", "17:30", 60, 1.0),
        ("Canada Place", "22:00", 90, 1.5),
        ("English Bay", "12:15", 45, 2.0),
        ("Vancouver Aquarium", "09:00", 120, 1.0),
    ]
]


def summary(times):
    vals = sorted(times)

    def pct(p):
        return vals[math.ceil(len(vals) * p / 100) - 1]

    return dict(
        n=len(times),
        mean_ms=st.mean(times),
        median_ms=st.median(times),
        p95_ms=pct(95),
        p99_ms=pct(99) if len(vals) >= 100 else None,
        max_ms=max(vals),
    )


def http(i):
    c = HTTPConnection("127.0.0.1", port, timeout=30)
    t = now()
    try:
        c.request(
            "POST",
            "/api/search",
            json.dumps(queries[i % len(queries)]),
            {"Content-Type": "application/json"},
        )
        r = c.getresponse()
        body = r.read()
        status = r.status
        if status == 200 and "counts" not in json.loads(body):
            status = "missing counts"
        return ((now() - t) * 1000, status, len(body))
    except Exception as err:
        return ((now() - t) * 1000, type(err).__name__, 0)
    finally:
        c.close()


def bench(users):
    stop = threading.Event()
    rss = []

    def sample():
        while not stop.is_set():
            rss.append(proc.memory_info().rss)
            stop.wait(0.01)

    thread = threading.Thread(target=sample)
    thread.start()
    try:
        with cf.ThreadPoolExecutor(max_workers=users) as pool:
            cpu = sum(proc.cpu_times()[:2])
            t = now()
            raw = list(pool.map(http, range(100)))
            secs = now() - t
            cpu = sum(proc.cpu_times()[:2]) - cpu
    finally:
        stop.set()
        thread.join()
    stats = summary([v[0] for v in raw])
    stats.update(
        users=users,
        wall_s=secs,
        throughput=len(raw) / secs,
        cpu_s=cpu,
        cpu_pct_one_core=100 * cpu / secs,
        peak_rss_mb=max(rss) / 1e6,
        errors=sum(r[1] != 200 for r in raw),
        mean_bytes=st.mean(r[2] for r in raw),
    )
    print(stats, flush=True)
    (out / f"http_{users}.json").write_text(json.dumps(raw))
    return stats


result = dict(
    python=sys.version,
    platform=platform.platform(),
    logical=psutil.cpu_count(),
    available_ram=psutil.virtual_memory().total,
    queries=queries,
    starts=[],
    bench=[],
)
if Path("/proc/cpuinfo").exists():
    result["cpu"] = next(
        (
            s.split(":")[-1].strip()
            for s in Path("/proc/cpuinfo").read_text().splitlines()
            if s.startswith("model name")
        ),
        None,
    )
for trial in range(3):
    t = now()
    child = subprocess.Popen(
        [sys.executable, "-m", "backend", "--port", "0"],
        stdout=subprocess.PIPE,
        text=True,
        env=dict(os.environ, PYTHONDONTWRITEBYTECODE="1"),
    )
    try:
        line = child.stdout.readline()
        startup = now() - t
        port = int(line.split("127.0.0.1:")[1].split()[0])
        proc = psutil.Process(child.pid)
        result["starts"].append([startup, proc.memory_info().rss])
        if trial == 2:
            for i in range(10):
                assert http(i)[1] == 200
            for users in (1, 5, 10, 25, 50):
                result["bench"].append(bench(users))
    finally:
        child.send_signal(signal.SIGINT)
        child.wait(timeout=10)
        child.stdout.close()


def samples(f, n):
    vals = []
    for _ in range(n):
        t = now()
        f()
        vals.append((now() - t) * 1000)
    return summary(vals)


timings = result["components"] = {}
raw = json.loads(gzip.decompress(Path("backend/assets/roads.json.gz").read_bytes()))
timings["graph"] = samples(lambda: RoadNetwork(raw), 3)
timings["csv_decode"] = samples(
    lambda: (
        [
            search.read_csv(p, "")
            for p in list((search.BASE / "01_Cleaned_Data").glob("*.csv"))
            if p.stem
            in (
                "parking_locations",
                "parking_meters",
                "parking_hours",
                "parking_rates",
                "parking_restrictions",
                "free_parking",
                "conditional_offers",
                "stanley_park_stations",
            )
        ]
        + [
            search.read_csv(search.BASE / n, "")
            for n in (
                "05_Manual_Review/research_leads.csv",
                "07_Historical_Data/park_board_2027.csv",
            )
        ]
    ),
    5,
)
timings["engine"] = samples(search.Engine, 3)
e = search.Engine()
q = queries[0]
s = search.parse_stay(dict(search.DEFAULTS, **q))
point, start = e.origin(q)
for label, f, n in [
    ("resolve", lambda: e.places.resolve("Rogers Arena"), 1000),
    ("suggest", lambda: e.places.suggest("605 Expo"), 30),
    ("snap", lambda: e.roads.snap(*search.coordinates(point), max_gap=150), 200),
    ("route_tree", lambda: e.roads.distances(start, 1500), 40),
    ("meter", lambda: pricing.meter_estimate(e.rates["cov-630915"], s), 1000),
    (
        "facility",
        lambda: pricing.facility_estimate(
            e.locations["i1888"], e.rates["i1888"], e.hours["i1888"], s
        ),
        500,
    ),
    ("search", lambda: e.search(q), 30),
    ("wide_search", lambda: e.search(dict(q, radius_km=12)), 5),
]:
    timings[label] = samples(f, n)
prof = cProfile.Profile()
prof.enable()
for _ in range(3):
    for q in queries:
        e.search(q)
prof.disable()
stream = io.StringIO()
pstats.Stats(prof, stream=stream).strip_dirs().sort_stats("cumulative").print_stats(40)
(out / "profile.txt").write_text(stream.getvalue())
if hasattr(e, "_price"):
    result["tariff_cache"] = e._price.cache_info()._asdict()
result["caches"] = {
    f.__name__: f.cache_info()._asdict()
    for f in [pricing.minute, pricing.matches, pricing.cents]
    if hasattr(f, "cache_info")
}
(out / "performance.json").write_text(json.dumps(result, indent=2))
