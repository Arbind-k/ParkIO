"""Inventory both runtime and offline inputs and reconcile local representations."""

from __future__ import annotations

import ast
import csv
import gzip
import hashlib
import json
import sqlite3
import subprocess
import sys
import tempfile
import zipfile
from collections import Counter, defaultdict
from contextlib import closing
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
from zoneinfo import ZoneInfo

import numpy as np
from pypdf import PdfReader
from pyproj import Geod
from scipy.sparse import csr_matrix
from scipy.sparse.csgraph import connected_components
from shapely.geometry import Point, Polygon, shape
from shapely.ops import unary_union

sys.path.insert(0, str(Path.cwd()))
from backend.clock import holidays, local
from backend.search import Engine

csv.field_size_limit(10_000_000)
root = Path.cwd()
clean = Path("ParkIO_Cleaned_Data")
raw = Path("data")


def read(path):
    with path.open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f, strict=True))


def one(name):
    return read(next(clean.glob("*/" + name + ".csv")))


def write(path, rows):
    with path.open("w", newline="") as f:
        w = csv.DictWriter(f, rows[0].keys())
        w.writeheader()
        w.writerows(rows)


def same(x, y):
    if x == y or (x in ("", None) and y in ("", None)):
        return True
    if x in ("True", "False") and type(y) is int:
        return int(x == "True") == y
    if isinstance(y, bool):
        return str(x).lower() == str(y).lower()
    if isinstance(y, (int, float)):
        try:
            return Decimal(str(x)) == Decimal(str(y))
        except ArithmeticError:
            return False
    return str(x) == str(y)


def validate(out):
    # The source validator expects the December guide README, not the revised app guide.
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "source.zip"
        with zipfile.ZipFile(path, "w") as z:
            for row in one("file_inventory"):
                p = Path(row["original_path"])
                ref = (
                    Path("audit/baseline/README.md.orig")
                    if str(p) == "README.md"
                    else p
                )
                if not ref.exists():
                    ref = p
                z.write(ref, "ParkIO-main/" + str(p))
        with (out / "source_validation.csv").open("wb") as f:
            subprocess.run(
                [
                    sys.executable,
                    str(clean / "06_Documentation/validate.py"),
                    str(path),
                ],
                stdout=f,
                check=True,
            )
    result = {}
    source = {r["original_path"]: r["purpose"] for r in one("file_inventory")}
    usage = {
        "parking_locations": "master, labels and eligibility",
        "parking_meters": "vehicle, service and overnight screening",
        "parking_hours": "fee vs access windows",
        "parking_restrictions": "exclude restricted curb IDs",
        "parking_rates": "base prices, caps, passes and event indicators",
        "free_parking": "explicit overnight shortlist",
        "conditional_offers": "separate benefits only",
        "stanley_park_stations": "lot 62 machine coordinates and exclusions",
        "park_board_2027": "approved 2027 schedules",
        "research_leads": "unranked tips",
        "area_vertices": "offline city builder polygons",
        "pricing_test_results": "imported test oracle",
    }
    inventory = []
    for p in sorted(Path(".").rglob("*")):
        if (
            not p.is_file()
            or p.parts[0]
            not in ("backend", "data", clean.name, "README.md", "LICENSE", ".DS_Store")
            or any(k in p.parts for k in ("__pycache__", ".ruff_cache", ".venv"))
        ):
            continue
        b = p.read_bytes()
        cols, rows = "", None
        use = "Application, tests, configuration or project documentation"
        if p.parts[0] == clean.name:
            use = usage.get(
                p.stem,
                "Archived "
                + p.parts[1].split("_", 1)[-1].replace("_", " ")
                + " / "
                + p.stem.replace("_", " "),
            )
        if p.parts[0] == "data":
            use = "Legacy export / " + source.get(str(p), p.stem)
        if p.suffix == ".csv":
            with p.open(encoding="utf-8-sig", newline="") as file:
                rr = csv.reader(file, strict=True)
                names = next(rr)
                cols = len(names)
                rows = 0
                for r in rr:
                    if len(r) != cols:
                        raise ValueError(p)
                    rows += 1
        elif p.suffix in (".json", ".geojson", ".code-workspace", ".gz"):
            doc = json.loads(gzip.decompress(b) if p.suffix == ".gz" else b)
            rows = len(
                doc.get(
                    "features",
                    doc.get("nodes", doc.get("locations", doc.get("addresses", doc))),
                )
            )
            cols = " ".join(doc)
            if p.suffix == ".gz":
                use = (
                    "Runtime map and place data"
                    if p.name.startswith("city")
                    else "Runtime car graph and supplemental local names"
                )
        elif p.suffix == ".pdf":
            pdf = PdfReader(p)
            rows = len(pdf.pages)
            cols = f"{sum(len(pg.extract_text()) for pg in pdf.pages)} extracted characters"
        elif p.suffix == ".sqlite":
            with closing(sqlite3.connect(f"file:{p}?mode=ro", uri=True)) as db:
                rows = len(
                    db.execute(
                        "SELECT name FROM sqlite_master WHERE type='table'"
                    ).fetchall()
                )
        elif p.name == ".DS_Store":
            use = "macOS Finder metadata, excluded from delivery"
        else:
            text = b.decode("utf-8")
            rows = len(text.splitlines())
            if p.suffix == ".py":
                ast.parse(text)
                if p.parts[0] == "backend":
                    use = (
                        ast.get_docstring(ast.parse(text)) or "Package marker"
                    ).splitlines()[0]
        inventory.append(
            dict(
                path=str(p),
                bytes=len(b),
                rows_features_pages_or_lines=rows,
                fields_or_keys=cols,
                use=use,
                sha256=hashlib.sha256(b).hexdigest(),
            )
        )
    write(out / "inventory.csv", inventory)
    result["files"] = len(inventory)
    result["all_export_checks"] = Counter(
        r["result"] for r in read(out / "source_validation.csv")
    )
    legacy = []
    with closing(sqlite3.connect("file:data/parking.sqlite?mode=ro", uri=True)) as db:
        result["sqlite_integrity"] = db.execute("pragma integrity_check").fetchall()
        result["sqlite_fk_exceptions"] = len(
            db.execute("pragma foreign_key_check").fetchall()
        )
        for p in sorted(raw.glob("*.csv")):
            records = read(p)
            cursor = db.execute('SELECT * FROM "' + p.stem + '" ORDER BY rowid')
            fields = [c[0] for c in cursor.description]
            cells = cursor.fetchall()
            assert set(fields) == set(records[0])
            differences = sum(
                not same(row[k], v)
                for row, values in zip(records, cells)
                for k, v in zip(fields, values)
            )
            legacy.append(
                dict(
                    table=p.stem,
                    rows=len(records),
                    columns=len(fields),
                    sqlite_rows=len(cells),
                    different_cells=differences,
                )
            )
    write(out / "sqlite.csv", legacy)
    result["sqlite_csv_differences"] = sum(r["different_cells"] for r in legacy)
    fields = {}
    legacy_json = json.loads((raw / "Vancouver_Parking.json").read_text())["locations"]
    lookup = {r["id"]: r for r in legacy_json}
    master = read(raw / "locations.csv")
    fields["json_master_differences"] = sum(
        not same(v, lookup[r["id"]].get(k)) for r in master for k, v in r.items()
    )
    for child, tab in [
        ("rates", "rates"),
        ("restrictions", "restrictions"),
        ("free_options", "free_parking"),
    ]:
        children = defaultdict(list)
        for t in read(raw / (tab + ".csv")):
            children[t["id"]].append(t)
        fields[tab + "_child_count_disagreements"] = sum(
            len(x[child]) != len(children[x["id"]]) for x in legacy_json
        )
        fields[tab + "_child_field_disagreements"] = sum(
            not same(source[k], v)
            for x in legacy_json
            for z, source in zip(x[child], children[x["id"]])
            for k, v in z.items()
            if k in source
        )
    for name, table, key in [
        ("parking", master, "id"),
        (
            "stanley_park_stations",
            read(raw / "stanley_park_stations.csv"),
            "station_id",
        ),
    ]:
        index = {r[key]: r for r in table}
        geometry = json.loads((raw / (name + ".geojson")).read_text())["features"]
        fields[name + "_coord_disagreements"] = sum(
            (float(index[x["id"]]["longitude"]), float(index[x["id"]]["latitude"]))
            != tuple(x["geometry"]["coordinates"])
            for x in geometry
        )
        fields[name + "_attribute_disagreements"] = sum(
            not same(index[f["id"]][k], v)
            for f in geometry
            for k, v in f["properties"].items()
        )
    cards, _ = json.JSONDecoder().raw_decode(
        (raw / "Vancouver_Parking_Guide.html").read_text().split("const data=", 1)[1]
    )
    fields["html_cards"] = len(cards)
    fields["missing_location_ids_in_cards"] = len(
        set(lookup) - {c["id"] for c in cards}
    )
    result["raw"] = fields
    e = Engine()
    g = e.roads
    osm = json.load(gzip.open("backend/assets/roads.json.gz"))
    city = json.load(gzip.open("backend/assets/city.json.gz"))
    a, b = zip(*((i, j) for i, items in enumerate(g.adj) for j, *_ in items))
    graph = csr_matrix((np.ones(len(a)), (a, b)), shape=(len(g.points),) * 2)
    result["roads"] = dict(
        node_count=len(g.points),
        edge_count=len(g.edges),
        arcs=len(a),
        directions=Counter(e[2] for e in g.edges),
        junctions=len(city["junctions"]),
        city_addresses=len(city["addresses"]),
        osm_places=len(osm["places"]),
        osm_addresses=len(osm["addresses"]),
        map_labels=len(city["map"]["labels"]),
        restrictions=Counter(r[3] for r in osm["turns"]),
        out_of_box=sum(
            not (49.254 <= y <= 49.325 and -123.177 <= x <= -123.076)
            for y, x in g.points
        ),
        strong_components=int(
            connected_components(
                graph, directed=True, connection="strong", return_labels=False
            )
        ),
        zero_edges=sum(m < 0.001 for m in g.lengths),
        duplicate_directed_edges=len(a) - graph.nnz,
    )
    poly = defaultdict(list)
    for v in one("area_vertices"):
        if v["geometry_type"] == "Polygon":
            poly[v["area"]].append((float(v["longitude"]), float(v["latitude"])))
    land = unary_union([Polygon(points).buffer(0) for points in poly.values()]).buffer(
        0
    )
    rebuilt = land.buffer(0.00155)
    actual = unary_union([Polygon(r) for r in city["coverage"]])
    geom = json.loads((raw / "areas.geojson").read_text())["features"]
    raw_area = unary_union(
        [
            shape(f["geometry"]).buffer(0)
            for f in geom
            if f["geometry"]["type"] == "Polygon"
        ]
    )
    result["boundary"] = dict(
        coverage_hausdorff_degrees=actual.hausdorff_distance(rebuilt),
        raw_hausdorff_degrees=land.hausdorff_distance(raw_area),
        raw_vertex_rings=len(poly),
        city_components=len(city["coverage"]),
    )
    if hasattr(e.places, "boundary"):
        result["point_in_polygon_mismatches"] = sum(
            e.places.boundary.contains(y, x) != actual.contains(Point(x, y))
            for name, y, x in osm["places"] + osm["addresses"]
        )
        result["civic_spread_over_150m"] = sum(
            d > 150 for d in e.places.spreads.values()
        )
    result["policies"] = Counter(r["use_policy"] for r in e.locations.values())
    result["rates_by_product"] = Counter(
        r["product"] for rs in e.rates.values() for r in rs
    )
    result["verification"] = Counter(
        r["verification_status"] for rs in e.rates.values() for r in rs
    )
    result["access"] = Counter(r["hours_basis"] for r in e.hours.values())
    result["review"] = Counter(
        (r["severity"] + " " + r["resolution_status"])
        for r in one("manual_review_required")
    )
    result["repeated_location_points"] = len(e.locations) - len(
        {(r["latitude"], r["longitude"]) for r in e.locations.values()}
    )
    result["source_dates"] = Counter(
        r["source_checked_on"] for r in e.locations.values()
    )
    result["meter_mismatch"] = sorted(getattr(e, "unmatched_meters", []))
    result["unmatched_station_or_facility"] = [k for k, s in e.snaps.items() if not s]
    result["entrance_notes_absent"] = sum(
        not t["entrance"] for k, t in e.locations.items() if k not in e.meters
    )
    result["unsupported_car_options"] = len(e.locations) - len(
        {k for k, t, s in e.options}
    )
    result["active"] = len(e.options)
    result["missing_prices"] = sum(
        not r["amount_cad"] for rs in e.rates.values() for r in rs
    )
    result["date_windows"] = Counter(
        "dated" if r["expiration_date"] or r["effective_date"] else "undated"
        for rs in e.rates.values()
        for r in rs
    )
    lots = [x for k, x in e.locations.items() if k not in e.meters]
    wgs = Geod(ellps="WGS84")
    near = []
    for i, t in enumerate(lots):
        for other in lots[:i]:
            d = wgs.inv(
                float(t["longitude"]),
                float(t["latitude"]),
                float(other["longitude"]),
                float(other["latitude"]),
            )[2]
            if d <= 25 or t["address_key"] and t["address_key"] == other["address_key"]:
                near.append(
                    dict(
                        first=t["location_id"],
                        second=other["location_id"],
                        distance_m=round(d, 3),
                        address1=t["address_label"],
                        address2=other["address_label"],
                        first_policy=t["use_policy"],
                        second_policy=other["use_policy"],
                        action="Review separately. No automated merge.",
                    )
                )
    write(out / "possible_duplicates.csv", near)
    result["candidate_facility_pairs"] = len(near)
    result["manual_pairs"] = sum(
        v["first_policy"] == v["second_policy"] == "manual_comparison" for v in near
    )
    result["holidays"] = {
        y: [str(d) for d in sorted(holidays(y))] for y in (2026, 2027)
    }
    zone = ZoneInfo("America/Vancouver")
    timestamps = [
        datetime(y, m, 15, 12, tzinfo=timezone.utc)
        for y in range(2025, 2028)
        for m in range(1, 13)
    ]
    result["zone_mismatch"] = [
        t.isoformat()
        for t in timestamps
        if t.astimezone(zone).replace(tzinfo=None) != local(t)
    ]
    (out / "data.json").write_text(json.dumps(result, indent=2))
    print(result["raw"], result["boundary"], result["sqlite_csv_differences"])


if __name__ == "__main__":
    validate(Path(sys.argv[1]))
