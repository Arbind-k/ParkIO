"""Run from either repository root. Argument is a fresh evidence directory."""

import csv
import gzip
import json
import math
import random
import sys
from collections import Counter
from pathlib import Path

import numpy as np
from reference import Oracle, distance
from shapely.geometry import Point, Polygon

sys.path.insert(0, str(Path.cwd()))
from backend.geo import inside, metres, project, street
from backend.search import Engine, SearchError, coordinates, hint


def write(path, rows, columns=None):
    with path.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, columns or rows[0].keys())
        w.writeheader()
        w.writerows(rows)


def stats(err, ref):
    a = np.array(err)
    b = np.abs(a)
    den = np.array(ref)
    rel = b[den > 1e-6] / den[den > 1e-6] * 100
    return dict(
        n=len(a),
        mae=float(b.mean()),
        median=float(np.median(b)),
        rmse=float(np.sqrt((a * a).mean())),
        p95=float(np.percentile(b, 95)),
        maximum=float(max(b)),
        bias=float(a.mean()),
        over=int(sum(a > 1e-8)),
        under=int(sum(a < -1e-8)),
        mean_abs_pct=float(rel.mean()),
        max_abs_pct=float(rel.max()),
    )


def probes(e):
    coords = []
    for label in [
        "Rogers Arena",
        "BC Place",
        "Canada Place",
        "Waterfront Station",
        "Pacific Centre",
        "Vancouver Art Gallery",
        "Burrard & Robson",
        "Robson St & Granville St",
        "Gastown",
        "Yaletown",
        "Coal Harbour",
        "Vancouver Convention Centre",
        "Science World",
        "English Bay",
        "Vancouver Aquarium",
        "Stanley Park",
        "605 Expo Blvd",
        "657 Hornby Street",
    ]:
        try:
            choices = [e.places.resolve(label)]
        except SearchError as exc:
            assert exc.status == 409, label
            choices = exc.choices
        for item in choices:
            # Exercise ambiguous choices as explicit map points.
            query = (
                {"address": label}
                if len(choices) == 1
                else dict(zip(("latitude", "longitude"), coordinates(item)))
            )
            coords.append((label, item["label"], query, coordinates(item)))
    rng = random.Random(164)
    for kind, refs in [
        ("junction", e.places.city["junctions"]),
        ("building", e.places.city["addresses"]),
    ]:
        for label, y, x in rng.sample(refs, 16):
            coords.append((kind, label, dict(latitude=y, longitude=x), (y, x)))
    ways = []
    g = e.roads
    for a, b, _, _, name, kind in g.edges:
        if kind == "service":
            y, x = np.mean([g.points[a], g.points[b]], axis=0).tolist()
            if inside(y, x, e.places.coverage):
                ways.append((y, x))
    for y, x in rng.sample(ways, 8):
        coords.append(
            ("service", "service midpoint", dict(latitude=y, longitude=x), (y, x))
        )
    for label, y, x in [
        ("arena pin", 49.277919, -123.109019),
        ("Hornby", 49.281063, -123.1242888),
        ("waterfront", 49.2893, -123.114),
        ("west park", 49.304, -123.155),
        ("False Creek", 49.272, -123.118),
        ("east of Main", 49.28, -123.09),
        ("Burnaby", 49.278, -122.918),
        ("south shore", 49.264, -123.12),
        ("far park", 49.308, -123.139),
        ("park interior", 49.301399, -123.140544),
    ]:
        coords.append((label, label, dict(latitude=y, longitude=x), (y, x)))
    for x, y in e.places.coverage[0][::300]:
        coords.append(
            ("boundary", "boundary vertex", dict(latitude=y, longitude=x), (y, x))
        )
    return coords


class Exhaustive:
    """All car segments, no grid or stopping rule. Reference scale via PROJ differentials."""

    def __init__(self, g):
        self.g = g
        self.ids = np.array(
            [
                i
                for i, r in enumerate(g.edges)
                if (
                    r[-1] not in ("motorway", "motorway_link", "trunk", "trunk_link")
                    or (
                        hasattr(g, "NAMED_FRONTAGES")
                        and r[-1] == "trunk"
                        and r[4] == "Seymour Street"
                    )
                )
                and g.lengths[i] >= 0.001
            ]
        )
        pts = np.array(g.points)
        ids = np.array([g.edges[i][:2] for i in self.ids])
        self.a = pts[ids[:, 0]]
        self.d = pts[ids[:, 1]] - self.a
        self.names = np.array([street(g.edges[i][4]) for i in self.ids])
        self.frontage = np.array([g.edges[i][-1] == "trunk" for i in self.ids])
        self.penalty = np.array(
            [
                14.0 * (g.edges[i][5] == "service")
                + 35.0 * ("viaduct" in g.edges[i][4].lower())
                for i in self.ids
            ]
        )

    def test(self, key, p, actual, name, maxgap, legacy):
        y, x = p
        scales = (
            (111220, 72740)
            if legacy
            else (
                distance((y - 0.0005, x), (y + 0.0005, x)) * 1000,
                distance((y, x - 0.0005), (y, x + 0.0005)) * 1000,
            )
        )
        dy, dx = scales
        py, px = y - self.a[:, 0], x - self.a[:, 1]
        sy, sx = self.d[:, 0], self.d[:, 1]
        t = np.clip(
            (py * sy * dy**2 + px * sx * dx**2) / ((sy * dy) ** 2 + (sx * dx) ** 2),
            0,
            1,
        )
        gaps = np.hypot((py - sy * t) * dy, (px - sx * t) * dx)
        penalties = self.penalty + (
            50 * (self.names != street(name)) if street(name) else 0
        )
        # Model eligibility independently of the production street matcher.
        allowed = ~self.frontage | (street(name) == "seymour st")
        if hasattr(self.g, "NAMED_FRONTAGES") and key in (
            "a9113",
            "a9149",
            "i116",
            "i2377",
            "precise-the-post-l5-l6",
            "precise-the-post-p1-p2",
        ):
            allowed &= self.names == street(name)
        score = np.where(allowed & (gaps <= maxgap), gaps + penalties, np.inf)
        k = int(score.argmin())
        j = int(
            np.where(
                ~self.frontage | (street(name) == "seymour st"), gaps, np.inf
            ).argmin()
        )
        expected = int(self.ids[k]) if np.isfinite(score[k]) else None
        delta = None
        if actual:
            z = int(np.searchsorted(self.ids, actual.edge))
            delta = float(score[z] - score[k])
            ok = abs(delta) < 1e-5 and abs(t[z] - actual.t) < 1e-7
        else:
            ok = expected is None
        return dict(
            key=key,
            latitude=y,
            longitude=x,
            hint=name,
            threshold_m=maxgap,
            app_edge=actual.edge if actual else None,
            optimal_edge=expected,
            score_difference=delta,
            nearest_edge=int(self.ids[j]),
            nearest_m=gaps[j],
            app_gap_m=actual.gap if actual else None,
            geod_gap_m=distance(p, actual.point) if actual else None,
            street=self.g.edges[actual.edge][4] if actual else "",
            hint_mismatch=bool(
                actual and street(name) and self.g.names[actual.edge] != street(name)
            ),
            pass_or_tie=bool(ok),
        )


def main(out):
    e = Engine()
    g = e.roads
    raw = json.load(gzip.open("backend/assets/roads.json.gz"))
    oracle = Oracle(raw, g.lengths)
    differences = list(oracle.compare_turns(g))
    write(
        out / "turns.csv",
        differences,
        "via from_edge to_edge from_way to_way app_permits reference_permits".split(),
    )
    legacy = not hasattr(g, "SNAP_LIMIT_M")
    geo = Exhaustive(g)
    summary = dict(
        segments=len(g.edges),
        directed_states=len(oracle.states),
        junction_transitions=sum(len(oracle.outs[j]) for i, j, _, _ in oracle.states),
        turn_discrepancies=len(differences),
    )
    poly = Polygon(e.places.coverage[0])
    west, south, east, north = poly.bounds
    rng = random.Random(20261222)
    grid = [
        (float(y), float(x))
        for y in np.linspace(south, north, 41)
        for x in np.linspace(west, east, 41)
        if poly.covers(Point(x, y))
    ]
    pairs = (
        [(p, rng.choice(grid)) for p in grid for _ in range(5)]
        + [((y, x), (y + 0.0001, x)) for y, x in grid]
        + [((y, x), (y, x + 0.0001)) for y, x in grid]
    )
    ref = [distance(p, q) for p, q in pairs]
    summary.update(
        bounds=poly.bounds,
        grid_points=len(grid),
        projection=stats(
            [math.dist(project(*p), project(*q)) - d for (p, q), d in zip(pairs, ref)],
            ref,
        ),
        geographic=stats([metres(p, q) - d for (p, q), d in zip(pairs, ref)], ref),
    )
    true = [distance(g.points[a], g.points[b]) for a, b, *_ in g.edges]
    summary["edge_lengths"] = stats(np.array(g.lengths) - true, true)
    checks = []
    targets = {}

    def record(key, p, s, name):
        checks.append(
            geo.test(key, p, s, name, 180 if legacy else g.SNAP_LIMIT_M, legacy)
        )
        targets[key] = s

    for k, snap in e.snaps.items():
        site = getattr(e, "route_sites", e.locations)[k]
        record(k, coordinates(site), snap, hint(site))
    for k, t, snap in e.options:
        if t:
            record(t["station_id"], coordinates(t), snap, "")
    for t, y, x, snap in e.tip_points:
        record(t["lead_id"], (y, x), snap, "")
    pins = []
    rows = []
    lengths = []
    errors = []
    for ix, (label, resolved, q, p) in enumerate(probes(e)):
        case = f"P{ix + 1:02d}"
        pin = dict(
            pin_id=case,
            query=label,
            resolved_as=resolved,
            latitude=p[0],
            longitude=p[1],
            status=200,
            message="",
            road="",
            origin_gap_m="",
            paid_returned=0,
            all_checked=0,
        )
        pins.append(pin)
        try:
            place, start = e.origin(q)
            result = e.search(
                dict(
                    q,
                    arrival="2026-12-22T10:00",
                    duration_minutes=60,
                    radius_km=6,
                    limit=20,
                    sort="nearest",
                )
            )
        except SearchError as exc:
            pin.update(status=exc.status, message=str(exc))
            continue
        start_hint = (
            place["label"].split(" · ")[-1]
            if place["source"]
            in (
                "City address",
                "address",
                "facility address",
                "entrance reference",
                "meter block, approximate",
            )
            else ""
        )
        checks.append(
            geo.test(
                case,
                p,
                start,
                start_hint,
                550 if legacy else (250 if q.get("address") == "Stanley Park" else 150),
                legacy,
            )
        )
        oracle.solve(start)
        tree = g.distances(start, 6000)
        pin.update(
            road=result["origin"]["road"],
            origin_gap_m=distance(p, start.point),
            paid_returned=len(result["paid"]),
        )
        for group in result["counts"]:
            for index, item in enumerate(result[group], 1):
                key = (
                    item.get("station_id")
                    or item.get("location_id")
                    or item.get("lead_id")
                )
                end = targets[key]
                path = item["road_path"]
                route = tree.route(end)
                m = route[0]
                alternative = oracle.to(end)
                err = abs(m - alternative)
                straight = distance(p, coordinates(item))
                chord = distance(start.point, end.point)
                trace = math.fsum(distance(a, b) for a, b in zip(path, path[1:]))
                lengths.append(trace)
                errors.append(m - trace)
                status = oracle.check(tree, end, path, route)
                if m > 6000 or abs(item["driving_km"] * 1000 - m) > 0.500001:
                    status = "radius/display"
                if err > 1e-6:
                    status += " nonoptimal"
                pin["all_checked"] += 1
                rows.append(
                    dict(
                        test_id=f"{case}-{group}-{index}",
                        query=label,
                        source=place["source"],
                        original_latitude=p[0],
                        original_longitude=p[1],
                        resolved_latitude=place["latitude"],
                        resolved_longitude=place["longitude"],
                        snapped_latitude=start.point[0],
                        snapped_longitude=start.point[1],
                        origin_gap_m=distance(p, start.point),
                        origin_street=pin["road"],
                        origin_edge=start.edge,
                        group=group,
                        parking_id=key,
                        parking_latitude=item["latitude"],
                        parking_longitude=item["longitude"],
                        access_latitude=end.point[0],
                        access_longitude=end.point[1],
                        access_street=item["approach_street"],
                        access_edge=end.edge,
                        destination_gap_m=distance(end.point, coordinates(item)),
                        straight_line_m=straight,
                        snapped_chord_m=chord,
                        parkio_drive_m=m,
                        displayed_km=item["driving_km"],
                        reference_drive_m=alternative,
                        absolute_error_m=err,
                        percentage_error=100 * err / alternative
                        if alternative
                        else None,
                        geodesic_path_m=trace,
                        weight_error_m=m - trace,
                        path_valid=status == "pass",
                        verification_status=status,
                        notes="Shared graph only. Access and surface travel unverified.",
                    )
                )
    write(out / "DISTANCE_VALIDATION.csv", rows)
    write(out / "pins.csv", pins)
    write(out / "snaps.csv", checks)
    summary.update(
        pins=len(pins),
        accepted=sum(r["status"] == 200 for r in pins),
        five_or_more=sum(r["paid_returned"] >= 5 for r in pins),
        pairs=len(rows),
        unique_od=len(
            {
                (r["original_latitude"], r["original_longitude"], r["parking_id"])
                for r in rows
            }
        ),
        groups=Counter(r["group"] for r in rows),
        results=Counter(r["verification_status"] for r in rows),
        snap_checks=len(checks),
        snap_failures=sum(not c["pass_or_tie"] for c in checks),
        weighted_off_nearest=sum(
            1
            for c in checks
            if c["app_edge"] is not None and c["app_gap_m"] > c["nearest_m"] + 0.001
        ),
        hint_mismatches=sum(c["hint_mismatch"] for c in checks),
        shorter_than_chord_by_2cm=sum(
            r["parkio_drive_m"] + 0.02 < r["snapped_chord_m"] for r in rows
        ),
        path_weights=stats(errors, lengths),
        shortest=stats(
            [r["absolute_error_m"] for r in rows],
            [r["reference_drive_m"] for r in rows],
        ),
    )
    (out / "spatial.json").write_text(json.dumps(summary, indent=2))
    print(summary["results"], summary["snap_failures"], summary["turn_discrepancies"])


if __name__ == "__main__":
    main(Path(sys.argv[1]))
