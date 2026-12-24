"""Exhaust all snapshot candidates for queries with independently transcribed in-range tariffs."""

import csv
import gzip
import json
import sys
from datetime import datetime
from math import ceil
from pathlib import Path

from prices import meter_reference
from reference import Oracle

sys.path.insert(0, str(Path.cwd()))
from backend.geo import street
from backend.search import Engine


# Whole dollars in literals, cents in ranking. Only used for these dates and visits.
def garage(k, s, t, n, event):
    h = t.hour * 60 + t.minute
    assert h >= 540 and h + n <= 1440
    a = max(0, min(h + n, 1080) - h)
    b = n - a
    if k == "a9113":
        # Operator lists hourly + tax, export uses half-hours. No ranked price.
        return None
    if k == "i1888":
        return None if event or h + n > 1380 else min(15, ceil(n / 120) * 2)
    if k == "easy-161":
        return (
            None
            if event
            else min(15.25, ceil(a / 60) * 3.75) + min(14.25, ceil(b / 60) * 3.75)
        )
    if k == "easy-31":
        return min(21, ceil(a / 30) * 4.98) + min(15.95, ceil(b / 30) * 4.98)
    if k == "easy-8":
        return min(18.75, ceil(a / 60) * 8.25) + min(15.50, ceil(b / 30) * 8.25)
    if k == "easy-55":
        premium = t.weekday() in (3, 4, 5) or t.day == 25
        return (
            None
            if event
            else min(17.75, ceil(a / 60) * 7.75) + (16.5 if premium else 17) * bool(b)
        )
    if k == "easy-62":
        if h + n > 1380:
            return None
        return min(
            12.75
            if s["purchase_check"] == "day_candidate"
            and s["day_pass_screen"] == "candidate_only"
            else 999,
            ceil(n / 60) * 4.25,
        )
    if k == "precise-park-place":
        if h + n > 1380:
            return None
        weekend = t.weekday() >= 5 or t.day == 25
        return min(
            8.75 if weekend else 28.25, ceil(a / 30) * (3 if weekend else 4.25)
        ) + 5.25 * bool(b)
    if k == "easy-1":
        return min(28.50, ceil(a / 60) * 10.5) + 11.50 * bool(b)
    raise AssertionError(f"Unmodelled reachable tariff {k} at {t}")


def main(out):
    e = Engine()
    g = e.roads
    oracle = Oracle(json.load(gzip.open("backend/assets/roads.json.gz")), g.lengths)
    results = []

    def identity(r):
        return (r.get("station_id") or r["location_id"]) if r else ""

    # Independently recreate eligibility from the source tables, using the same matched endpoints.
    loc = list(e.locations.items())
    targets = []
    for k, row in loc:
        if (
            row["access"] not in ["public", "limited_public"]
            or row["vehicle"] != "Any Vehicle"
        ):
            continue
        if k in e.meters:
            m = e.meters[k]
            if (
                m["use_policy"] != "meter_estimate"
                or m["ordinary_search"] != "TRUE"
                or m["overnight_shortlist"] != "TRUE"
                or m["full_sign_check"]
                or k in e.restricted
            ):
                continue
        elif (
            row["use_policy"] != "manual_comparison"
            or row["rate_status"] != "public_short_stay_listed"
        ):
            continue
        if k == "easy-62":
            for station in e.stations:
                if station["regular_car_check"] != "bus_area" and station[
                    "purchase_check"
                ] not in ["disputed", "closure"]:
                    targets.append(
                        (
                            k,
                            station,
                            g.snap(
                                float(station["latitude"]),
                                float(station["longitude"]),
                                max_gap=getattr(g, "SNAP_LIMIT_M", 180),
                            ),
                        )
                    )
        else:
            matched = e.snaps[k]
            if (
                matched
                and k in e.meters
                and hasattr(e, "unmatched_meters")
                and g.names[matched.edge] != street(row["address_label"])
            ):
                continue
            targets.append((k, None, matched))
    for name, km in [
        ("Rogers Arena", 0.4),
        ("BC Place", 0.30),
        ("Gastown", 0.26),
        ("Yaletown", 0.4),
        ("English Bay", 0.27),
        ("Coal Harbour", 0.30),
        ("Vancouver Aquarium", 1.2),
        ("657 Hornby Street", 0.2),
        ("Rogers Arena", 0.01),
    ]:
        point, start = e.origin(dict(address=name))
        oracle.solve(start)
        possible = [(k, s, oracle.to(end)) for k, s, end in targets if end]
        for day, time, n, mode in [
            (22, "10:00", 60, "unknown"),
            (22, "10:00", 180, "regular"),
            (19, "17:30", 60, "regular"),
            (25, "12:00", 120, "unknown"),
            (22, "18:00", 60, "event"),
            (22, "22:00", 60, "unknown"),
        ]:
            iso = f"2026-12-{day}T{time}"
            t = datetime.fromisoformat(iso)
            paid = []
            free = []
            seen = set()
            reached = 0
            for k, s, distance in possible:
                if distance > km * 1000:
                    continue
                reached += 1
                record = e.locations[k]
                if k in e.meters:
                    value = meter_reference(e.meters[k], t, n)
                    label = (
                        record["latitude"],
                        record["longitude"],
                        record["payment_zone"],
                        e.meters[k]["direction"],
                        value,
                    )
                    if label in seen:
                        continue
                    seen.add(label)
                else:
                    value = garage(k, s, t, n, mode == "event")
                if value is not None:
                    (paid if value else free).append(
                        (
                            round(100 * value),
                            float(distance),
                            s["station_id"] if s else k,
                        )
                    )
            paid.sort()
            free.sort()
            by_distance = sorted(paid, key=lambda x: (x[1], x[2]))
            best = [a[0][2] if a else "" for a in [paid, by_distance, free]]
            q = dict(
                address=name,
                radius_km=km,
                arrival=iso,
                duration_minutes=n,
                event=mode,
                include_tips=False,
            )
            for order, limit in [("cheapest", 1), ("nearest", 20)]:
                r = e.search(dict(q, limit=limit, sort=order))
                actual = [
                    identity(r["best"][key])
                    for key in ("cheapest_paid", "nearest_paid", "nearest_no_meter_fee")
                ]

                def items(group, r=r):
                    return [
                        (identity(x), round(x["estimated_total_cad"] * 100))
                        for x in r[group]
                    ]

                def expected(seq, limit=limit):
                    return [(v[2], v[0]) for v in seq[:limit]]

                ok = (
                    actual == best
                    and items("paid")
                    == expected(paid if order == "cheapest" else by_distance)
                    and items("no_meter_fee") == expected(free)
                    and r["counts"]["paid"] == len(paid)
                    and r["counts"]["no_meter_fee"] == len(free)
                )
                results.append(
                    dict(
                        **q,
                        sort=order,
                        limit=limit,
                        scanned=len(targets),
                        in_radius=reached,
                        paid=len(paid),
                        waiver=len(free),
                        returned_paid_count=r["counts"]["paid"],
                        returned_waiver_count=r["counts"]["no_meter_fee"],
                        reference_best="|".join(best),
                        app_best="|".join(actual),
                        status="PASS" if ok else "FAIL",
                    )
                )
    with (out / "ranking.csv").open("w", newline="") as f:
        w = csv.DictWriter(f, results[0].keys())
        w.writeheader()
        w.writerows(results)
    print("Rank", len(results), sum(x["status"] == "FAIL" for x in results))


if __name__ == "__main__":
    main(Path(sys.argv[1]))
