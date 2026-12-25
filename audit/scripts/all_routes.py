"""Reproduce the finite parking endpoint sweep. Run from the project root."""

import csv
import gzip
import hashlib
import json
import math
import sys
from collections import Counter
from pathlib import Path

from reference import Oracle, distance
from spatial import probes

sys.path.insert(0, str(Path.cwd()))
from backend.search import MAX_KM, Engine, SearchError


def run(out):
    out.mkdir(parents=True, exist_ok=True)
    e = Engine()
    g = e.roads
    source = Path("backend/assets/roads.json.gz")
    oracle = Oracle(json.loads(gzip.decompress(source.read_bytes())), g.lengths)
    destinations, origins = {}, {}

    def index(table, label, s):
        if s is None:
            return
        key = s.edge, s.t
        table.setdefault(key, [s, []])[1].append(label)

    for k, station, s in e.options:
        if k in e.unmatched_meters:
            continue
        index(destinations, station["station_id"] if station else k, s)
    for o in e.offers:
        index(destinations, o["offer_id"], e.snaps[o["location_id"]])
    for t, _, _, s in e.tip_points:
        index(destinations, t["lead_id"], s)
    for s, ids in destinations.values():
        index(origins, ids[0], s)
    # Add the independent probe origins, actual pin matching at each source site,
    # and all civic coordinates with the screenshot's ambiguous address.
    pins = [(f"probe_{i:02d}", q) for i, (_, _, q, _) in enumerate(probes(e), 1)]
    pins += [
        (f"pin_{k}", dict(lat=float(loc["latitude"]), lon=float(loc["longitude"])))
        for k, loc in e.locations.items()
    ]
    pins += [
        (f"entrance_{k}", dict(lat=float(loc["latitude"]), lon=float(loc["longitude"])))
        for k, loc in e.route_sites.items()
        if loc.get("access_note")
    ]
    pins += [
        (f"expo89_{i}", dict(lat=y, lon=x))
        for i, (label, y, x) in enumerate(e.places.city["addresses"])
        if label == "89 Expo Boulevard"
    ]
    rejected = []
    for name, q in pins:
        try:
            index(origins, name, e.origin(q)[1])
        except SearchError as err:
            rejected.append(dict(pin=name, request=q, message=str(err)))
    (out / "rejected_pins.json").write_text(json.dumps(rejected, indent=2) + "\n")
    counts = Counter()
    radius = int(MAX_KM * 1000)
    max_error = 0
    limit_failures = 0
    warnings = []
    with (out / "endpoints.csv").open("w", newline="") as stream:
        w = csv.writer(stream)
        w.writerow(
            ["role", "id", "edge", "fraction", "latitude", "longitude", "labels"]
        )
        for role, table in (("origin", origins), ("target", destinations)):
            for i, (s, ids) in enumerate(table.values()):
                w.writerow([role, i, s.edge, s.t, *s.point, "|".join(ids)])
    print("Checking", len(origins), "by", len(destinations), flush=True)
    with gzip.open(out / "routes.csv.gz", "wt", newline="", compresslevel=4) as f:
        writer = csv.writer(f)
        writer.writerow(["origin", "target", "app_m", "reference_m", "check"])
        for i, (start, _) in enumerate(origins.values()):
            oracle.solve(start)
            tree = g.distances(start, radius)
            # Separate pruned trees to check commonly selected search radii.
            limits = (
                [(r, g.distances(start, r)) for r in (250, 500, 1000, 1500, 3000)]
                if i % 32 == 0
                else []
            )
            for j, (end, _) in enumerate(destinations.values()):
                expected = float(oracle.to(end))
                path = tree.route(end)
                value = path[0] if path else None
                if not path:
                    status = (
                        "unreachable"
                        if math.isinf(expected)
                        else "beyond_radius"
                        if expected > radius
                        else "missing"
                    )
                else:
                    status = oracle.check(tree, end, tree.path(end, path[1]), path)
                    err = abs(value - expected)
                    max_error = max(max_error, err)
                    if err > 1e-6 or value > radius or value < 0:
                        status = "cost"
                    if value + 0.02 < distance(start.point, end.point):
                        status = "shorter_than_chord"
                if status not in ("pass", "unreachable", "beyond_radius"):
                    warnings.append((i, j, status, value, str(expected)))
                for r, small in limits:
                    test = small.route(end)
                    counts["radius_checks"] += 1
                    if (
                        bool(test) != (expected <= r)
                        or test
                        and abs(test[0] - expected) > 1e-6
                    ):
                        limit_failures += 1
                        warnings.append((i, j, "radius", r, str(expected)))
                counts[status] += 1
                writer.writerow(
                    [
                        i,
                        j,
                        "" if value is None else f"{value:.6f}",
                        f"{expected:.6f}",
                        status,
                    ]
                )
            if i % 100 == 0:
                print(i, counts, len(warnings), flush=True)
    report = dict(
        sha256={
            str(p): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in (
                source,
                Path("backend/geo.py"),
                Path("audit/scripts/reference.py"),
            )
        },
        cutoff_m=radius,
        origins=len(origins),
        targets=len(destinations),
        target_labels=sum(len(v[1]) for v in destinations.values()),
        pin_requests=len(pins),
        rejected_pin_requests=len(rejected),
        ordered_pairs=len(origins) * len(destinations),
        counts=counts,
        max_error_m=max_error,
        radius_failures=limit_failures,
        failures=len(warnings),
        first_failures=warnings[:30],
    )
    (out / "all_routes.json").write_text(json.dumps(report, indent=2) + "\n")
    print(report)
    if warnings:
        raise SystemExit("See all_routes.json")


if __name__ == "__main__":
    run(Path(sys.argv[1]))
