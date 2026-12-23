"""Prepare City addresses and compact map outlines. Runtime needs only the resulting file."""

import csv
import gzip
import json
import math
import re
import sys
from pathlib import Path

from shapely.geometry import Point, Polygon, shape
from shapely.ops import unary_union
from shapely.prepared import prep

ROOT = Path(__file__).resolve().parents[2]
ASSETS = ROOT / "backend/assets"
D = Path(sys.argv[1])


def features(name):
    return json.loads((D / name).read_bytes())["features"]


def xy(x, y):
    return (round((x + 123.16) * 72740, 1), round((49.316 - y) * 111220, 1))


def trace(g):
    if g.is_empty:
        return ""
    if g.geom_type == "LineString":
        return "M" + "L".join("%g %g" % xy(x, y) for x, y in g.coords)
    if g.geom_type == "Polygon":
        return "M" + "L".join("%g %g" % xy(x, y) for x, y in g.exterior.coords) + "Z"
    if g.geom_type == "Point":
        return ""
    return "".join(trace(k) for k in g.geoms)


def label(s):
    return " ".join(
        t if t in ["BC", "W", "E", "N", "S"] else t.title() for t in s.split()
    )


areas = {}
with (ROOT / "ParkIO_Cleaned_Data/01_Cleaned_Data/area_vertices.csv").open() as f:
    for r in csv.DictReader(f):
        if r["geometry_type"] == "Polygon":
            areas.setdefault(r["area"], []).append(
                (float(r["longitude"]), float(r["latitude"]))
            )
# The additional 120 m includes both curbs on the eastern boundary and nearby building pins.
land = unary_union([Polygon(a).buffer(0) for a in areas.values()]).buffer(0)
boundary = land.buffer(0.00155)
inside = prep(boundary)
source = prep(land)


def acceptable(p):
    return inside.contains(Point(p["lon"], p["lat"]))


places = set()
for item in features("property-addresses"):
    f = item["properties"]
    if (
        f["std_street"]
        and f["civic_number"]
        and (pt := f.get("geo_point_2d"))
        and acceptable(pt)
    ):
        places.add(
            (
                f["civic_number"] + " " + label(f["std_street"]),
                round(pt["lat"], 7),
                round(pt["lon"], 7),
            )
        )
intersections = set()
for f in json.loads((D / "street-intersections").read_bytes()):
    if f.get("xstreet") and (pt := f["geo_point_2d"]) and acceptable(pt):
        intersections.add(
            (
                label(f["xstreet"].replace(" AND ", " & ")),
                round(pt["lat"], 7),
                round(pt["lon"], 7),
            )
        )
paths = {"land": trace(land.simplify(0.000018))}
labels = []
major = re.compile(
    r"^(DENMAN|ROBSON|BURRARD|W GEORGIA|W PENDER|DAVIE|BEACH|PACIFIC|GRANVILLE|DUNSMUIR|CAMBIE|W HASTINGS|MAIN|E HASTINGS|GEORGIA VIADUCT|EXPO|NELSON|BROADWAY|HORNBY|HAMILTON|RICHARDS|SEYMOUR|HOWE|THURLOW|STANLEY PARK DRIVE|PIPELINE ROAD|W CORDOVA)\b"
)
for dataset, key in [
    ("block-outlines", "blocks"),
    ("parks-polygon-representation", "parks"),
    ("public-streets", "streets"),
    ("non-city-streets", "paths"),
]:
    parts = []
    for f in features(dataset):
        if not f.get("geometry"):
            continue
        g = shape(f["geometry"])
        if not source.intersects(g):
            continue
        part = g.intersection(land).simplify(0.000013)
        parts.append(trace(part))
        if key not in ("streets", "paths"):
            continue
        name = re.sub(
            r"^[0-9 -]+",
            "",
            f["properties"].get("hblock") or f["properties"].get("streetname") or "",
        )
        if not name or name == "WALKWAY" or g.geom_type != "LineString":
            continue
        if major.match(name):
            paths["major"] = paths.get("major", "") + trace(part)
        a, b = [xy(*g.coords[i]) for i in (0, -1)]
        if math.dist(a, b) < 48:
            continue
        angle = (math.degrees(math.atan2(b[1] - a[1], b[0] - a[0])) + 90) % 180 - 90
        labels.append(
            [
                *xy(*g.interpolate(0.5, normalized=True).coords[0]),
                round(angle),
                label(name).replace("Boulevard", "Blvd").replace("Drive", "Dr"),
                int(bool(major.match(name))),
            ]
        )
    paths[key] = "".join(parts)
geo = [list(poly.exterior.coords) for poly in getattr(boundary, "geoms", [boundary])]
doc = dict(
    addresses=sorted(places),
    junctions=sorted(intersections),
    coverage=geo,
    map={"paths": paths, "labels": sorted(labels, key=lambda p: -p[4])},
)
print(len(places), len(intersections), len(labels))
(ASSETS / "city.json.gz").write_bytes(
    gzip.compress(
        json.dumps(doc, separators=(",", ":"), ensure_ascii=False).encode(), mtime=0
    )
)
