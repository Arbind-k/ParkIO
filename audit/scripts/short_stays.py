"""Independent short meter expectations, lot invariants and 22 Dec replay."""

import csv
import gzip
import hashlib
import json
import math
import sys
from collections import Counter
from datetime import datetime, timedelta
from decimal import Decimal
from importlib.machinery import SourceFileLoader
from importlib.util import module_from_spec, spec_from_loader
from pathlib import Path

from prices import meter_reference

sys.path.insert(0, str(Path.cwd()))
from backend.clock import Stay
from backend.pricing import facility_estimate
from backend.search import Engine


def prior_pricer():
    # Reproduce the previous audited build against the same unmodified export.
    path = Path("audit/baseline/dec22/pricing.py.orig")
    sha = hashlib.sha256(path.read_bytes()).hexdigest()
    if sha != "64d80f3098cf3982f99f9e4f703904b91ddabd86a70028213fe7830a515a8ede":
        raise ValueError("Prior pricing snapshot changed")
    loader = SourceFileLoader("backend.dec22_pricing", str(path))
    module = module_from_spec(spec_from_loader(loader.name, loader))
    loader.exec_module(module)
    return module.facility_estimate


def meter_cases(engine, out):
    scenarios = []
    for day in (19, 22):
        end = datetime(2026, 12, day, 22)
        for n in range(1, 61):
            scenarios.append(
                (end - timedelta(minutes=n), 120, n, "evening_cad_per_hour")
            )
        scenarios.extend(
            [
                (end, 660, 0, None),
                (end, 661, 1, "day_cad_per_hour"),
                (end.replace(hour=8, minute=59), 1, 0, None),
                (end.replace(hour=8, minute=59), 2, 1, "day_cad_per_hour"),
                (end.replace(hour=9), 30, 30, "day_cad_per_hour"),
            ]
        )
    counts = Counter()
    meters = [
        (k, m) for k, m in engine.meters.items() if m["use_policy"] == "meter_estimate"
    ]
    with gzip.open(out / "meter_checks.csv.gz", "wt", newline="") as f:
        wr = csv.writer(f)
        wr.writerow(
            [
                "location",
                "arrival",
                "duration",
                "expected",
                "expected_cad",
                "actual",
                "actual_cad",
                "status",
            ]
        )
        for k, m in meters:
            for t, n, minutes, rate in scenarios:
                ref = meter_reference(m, t, n)
                if ref is None:
                    expected = "unavailable"
                elif not minutes:
                    expected = "off_hours_only"
                elif minutes < 5 or Decimal(m[rate]) * minutes < 60:
                    expected = "meter_minimum_unconfirmed"
                    ref = None
                else:
                    expected = "meter_estimate"
                result = engine._price(k, Stay(t, n), None)
                kind = result["price_basis"] if result else "unavailable"
                value = result and result["estimated_total_cad"]
                ok = kind == expected and value == ref
                if minutes and result:
                    ok &= result["meter_payment"]["paid_minutes"] == minutes
                if expected == "meter_minimum_unconfirmed" and result:
                    ok &= all(
                        part["amount_cad"] is None
                        if part["hourly_cad"]
                        else part["amount_cad"] == 0
                        for part in result["breakdown"]
                    )
                counts[kind] += 1
                counts["failed"] += int(not ok)
                wr.writerow(
                    [
                        k,
                        t.isoformat(timespec="minutes"),
                        n,
                        expected,
                        ref,
                        kind,
                        value,
                        "PASS" if ok else "FAIL",
                    ]
                )
    return dict(
        meters=len(meters),
        per_meter=len(scenarios),
        cases=len(scenarios) * len(meters),
        counts=counts,
    )


def lot_cases(engine, out):
    old = prior_pricer()
    targets = [(key, z) for key, z, _ in engine.options if key not in engine.meters]
    # Also price source facilities withheld for poor road matching. They stay
    # out of live search and out of the mapped comparison with the old build.
    unlinked = [
        key
        for key, x in engine.locations.items()
        if x["use_policy"] == "manual_comparison" and key not in {k for k, _ in targets}
    ]
    targets.extend((k, None) for k in unlinked)
    tallies = Counter()
    changes = []
    for_compare = 0
    now = datetime(2026, 12, 22)
    with gzip.open(out / "lot_checks.csv.gz", "wt", newline="") as f:
        wr = csv.writer(f)
        wr.writerow(
            [
                "location",
                "station",
                "arrival",
                "duration",
                "disposition",
                "price",
                "rates",
                "status",
            ]
        )
        for key, z in targets:
            rows = engine.rates[key]
            rates = {r["rate_id"]: r for r in rows}
            edges = {i * 60 for i in range(1, 25)}
            for r in rows:
                for col in ("start_local", "end_local"):
                    value = r[col]
                    if value:
                        h, m = map(int, value.split(":"))
                        edges.add((60 * h + m) or 1440)
            times = [
                (now + timedelta(minutes=end - before), n)
                for end in sorted(edges)
                for before, n in (
                    (2, 2),
                    (2, 3),
                    (2, 15),
                    (30, 30),
                    (30, 31),
                    (1, 60),
                    (1, 61),
                )
                if end >= before
            ]
            for t, n in times:
                s = Stay(t, n, "regular")

                args = (
                    engine.locations[key],
                    rows,
                    engine.hours[key],
                    s,
                    z,
                    engine.board,
                )
                q = facility_estimate(*args)
                if (
                    not z
                    and key not in unlinked
                    and t.minute == 58
                    and t.hour >= 5
                    and n == 15
                ):
                    before = old(*args)
                    for_compare += 1
                    left = before and before["estimated_total_cad"]
                    right = q and q["estimated_total_cad"]
                    if left != right:
                        changes.append(
                            [
                                key,
                                t.isoformat(timespec="minutes"),
                                n,
                                left,
                                right,
                                engine.locations[key]["address_label"],
                            ]
                        )
                ok = True
                price = q and q["estimated_total_cad"]
                parts = q["breakdown"] if q else []
                disposition = "estimated" if q else "withheld"
                if q and q["price_basis"] == "conflicting_rates":
                    disposition = "check_price"
                    ok = key == "a9113" and price is None and not parts
                elif q:
                    ok = price > 0 and bool(parts)
                    ok &= Decimal(str(price)) == sum(
                        Decimal(str(r["amount_cad"])) for r in parts
                    )
                    ok &= sum(r["stay_minutes"] for r in parts) == n
                    clock = s.start
                    for part in parts:
                        ok &= part["from"] == s.stamp(clock)
                        clock += part["stay_minutes"]
                        ok &= part["until"] == s.stamp(clock)
                        ok &= part["amount_cad"] >= 0
                        billed = part["billed_minutes"]
                        rule = rates[part["rate_id"]]
                        m = part["stay_minutes"]
                        if billed is not None:
                            ok &= billed >= m
                        if rule["product"] in ("hourly", "per_interval"):
                            step = int(rule["minutes"])
                            units = math.ceil(m / step)
                            ok &= billed == units * step
                            amount = part.get("uncapped_cad", part["amount_cad"])
                            ok &= Decimal(str(amount)) == units * Decimal(
                                rule["amount_cad"]
                            )
                        if rule["product"] == "first_hour":
                            ok &= billed == 60 + 30 * math.ceil(max(0, m - 60) / 30)
                        if rule["product"] == "duration":
                            ok &= billed == int(rule["minutes"])
                tallies["cases"] += 1
                tallies[disposition] += 1
                tallies["failed"] += int(not ok)
                wr.writerow(
                    [
                        key,
                        z["station_id"] if z else "",
                        t.isoformat(timespec="minutes"),
                        n,
                        disposition,
                        price,
                        "|".join(x["rate_id"] for x in parts),
                        "PASS" if ok else "FAIL",
                    ]
                )
    with (out / "changed_15min.csv").open("w", newline="") as f:
        wr = csv.writer(f)
        wr.writerow(
            ["location", "arrival", "duration", "dec22_cad", "current_cad", "address"]
        )
        wr.writerows(changes)
    return dict(
        locations=len({k for k, z in targets}),
        targets=len(targets),
        unlinked=unlinked,
        counts=tallies,
        comparison_cases=for_compare,
        changed_cases=len(changes),
        changed_sites=len({x[0] for x in changes}),
        reduced_cases=sum(
            1 for x in changes if x[4] is not None and x[3] is not None and x[4] < x[3]
        ),
        reduced_sites=len(
            {
                x[0]
                for x in changes
                if x[4] is not None and x[3] is not None and x[4] < x[3]
            }
        ),
    )


def main(out):
    out.mkdir(exist_ok=True, parents=True)
    engine = Engine()
    result = dict(meter=meter_cases(engine, out), facility=lot_cases(engine, out))
    (out / "short_stays.json").write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps(result, indent=2))
    if any(x["counts"]["failed"] for x in result.values()):
        raise SystemExit("See failed rows in short stay tables")


if __name__ == "__main__":
    main(Path(sys.argv[1]))
