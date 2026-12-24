"""Compare facility records with local mapped addresses and record approach changes."""

import csv
import json
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path.cwd()))
from backend.geo import metres, norm, street
from backend.integrity import coordinates
from backend.search import Engine, hint


def run(out):
    out.mkdir(parents=True, exist_ok=True)
    e = Engine()
    counts = Counter()
    corrections = []
    prior = Path("audit/evidence/after/snaps.csv")
    with prior.open(newline="") as f:
        earlier = {p["key"]: p for p in csv.DictReader(f)}
    rows = []
    for k, raw in e.locations.items():
        if k in e.meters:
            continue
        counts["facilities"] += 1
        site = e.route_sites[k]
        refs = [
            r
            for r in e.places.index.get(norm(raw["address_label"]), [])
            if r["source"] in ("City address", "address")
        ]
        p = coordinates(raw)
        q = coordinates(site)
        delta = min((metres(p, coordinates(r)) for r in refs), default=None)
        if refs:
            counts["address_matched"] += 1
            if delta > 150:
                counts["address_over_150m"] += 1
                if raw["use_policy"] == "manual_comparison":
                    counts["manual_over_150m"] += 1
        else:
            counts["no_external_point_in_map"] += 1
        snap = e.snaps.get(k)
        road = e.roads.edges[snap.edge][4] if snap else None
        old = earlier.get(k, {}).get("street")
        if snap and old != road:
            corrections.append(dict(key=k, before=old, current=road))
        if snap and hint(site) and street(hint(site)) != e.roads.names[snap.edge]:
            counts["street_review"] += 1
        if p != q:
            counts["adjusted_pin"] += 1
        rows.append(
            dict(
                location_id=k,
                address=raw["address_label"],
                use_policy=raw["use_policy"],
                source_lat=p[0],
                source_lon=p[1],
                map_address_source=refs[0]["source"] if refs else None,
                nearest_indexed_address_m=round(delta, 1)
                if delta is not None
                else None,
                reference_lat=q[0],
                reference_lon=q[1],
                prior_street=old,
                current_street=road,
                reference_to_road_m=round(snap.gap, 1) if snap else None,
                street_hint=hint(site),
                note=site.get("access_note", ""),
            )
        )
    with (out / "approaches.csv").open("w", newline="") as f:
        writer = csv.DictWriter(f, rows[0].keys())
        writer.writeheader()
        writer.writerows(rows)
    info = {
        "counts": counts,
        "approach_changes": corrections,
        "excluded_meter_streets": sorted(e.unmatched_meters),
    }
    (out / "approaches.json").write_text(json.dumps(info, indent=2) + "\n")
    print(json.dumps(info, indent=2))


if __name__ == "__main__":
    run(Path(sys.argv[1]))
