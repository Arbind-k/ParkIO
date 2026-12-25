"""Independent fee arithmetic from the meter export plus manually worked facility cases."""

import csv
import sys
from datetime import datetime
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

sys.path.insert(0, str(Path.cwd()))
from backend.clock import Stay
from backend.pricing import benefit, facility_estimate, meter_estimate
from backend.search import Engine


def meter_reference(m, t, n):
    """Read the wide meter table, independent of rate bands and production day matcher."""
    start = t.hour * 60 + t.minute
    charge = 0
    limits = []
    minutes = 0
    for day in (0, 1):
        weekend = (t.weekday() + day) % 7 in (5, 6)
        for switch, stop, key, field in [
            (540, 1080, "9am_6pm", "day_cad_per_hour"),
            (1080, 1320, "6pm_10pm", "evening_cad_per_hour"),
        ]:
            length = max(
                0, min(stop + day * 1440, start + n) - max(start, switch + day * 1440)
            )
            if length == 0:
                continue
            cap = m["limit_minutes_" + ("weekend_" if weekend else "") + key]
            raw = m["time_limit_" + ("weekend_" if weekend else "") + key]
            if not m[field] or not cap and "no" not in raw.lower():
                return None
            maximum = int(cap) if cap else 1440
            if length > maximum:
                return None
            limits.append(maximum)
            charge += Decimal(m[field]) * length
            minutes += length
    if limits and minutes > limits[0]:
        return None
    if not minutes:
        return 0.0 if m["overnight_shortlist"] == "TRUE" else None
    return float((charge / 60).quantize(Decimal(".01"), rounding=ROUND_HALF_UP))


# Independently worked snapshot cases. None means withhold, not a zero.
CASES = [
    ("i1888", "2026-12-22T10:00", 120, 2, "one 120-minute unit"),
    ("i1888", "2026-12-22T10:00", 121, 4, "second started unit"),
    ("i1888", "2026-12-22T22:00", 61, None, "exit after gate closes"),
    ("i1888", "2026-12-22T18:00", 60, None, "event, no ordinary estimate"),
    ("i1646", "2026-12-22T18:00", 120, 5.50, "4 x 3.50 limited by one 18–23 cap"),
    (
        "i1646",
        "2026-12-22T18:45",
        30,
        3.50,
        "one half hour despite day ceiling expiring at 19",
    ),
    ("i1646", "2026-12-22T10:00", 90, 9.50, "90-minute ticket cheaper than 3 x 3.50"),
    (
        "easy-90",
        "2026-12-22T10:00",
        300,
        35.50,
        "5 x 7.25 capped by 09–09 daily maximum",
    ),
    (
        "easy-90",
        "2026-12-22T09:00",
        1440,
        35.50,
        "13 daytime units + 10 flat, capped once",
    ),
    (
        "easy-90",
        "2026-12-22T21:00",
        780,
        24.50,
        "7.25 + 10 flat + 7.25 across 09 reset",
    ),
    ("easy-90", "2026-12-22T22:00", 660, 10, "one overnight flat"),
    ("easy-152", "2026-12-22T08:00", 240, 8.32, "4 x 2.60 capped at 8.32"),
    ("easy-152", "2026-12-22T19:00", 240, 6.24, "evening ceiling"),
    (
        "easy-152",
        "2026-12-22T17:45",
        30,
        5.20,
        "one started unit in each tariff window",
    ),
    ("easy-152", "2026-12-22T19:00", 240, None, "event, range kept separate"),
    ("easy-152", "2026-12-22T06:00", 1440, 14.56, "day and evening ceilings"),
    ("easy-8", "2026-12-22T18:00", 31, 15.50, "2 half hours at 8.25 then cap"),
    ("easy-8", "2026-12-22T23:30", 91, None, "gate after 01:00"),
    ("easy-39", "2026-12-19T05:00", 60, None, "uncovered between Friday and Saturday"),
    (
        "easy-39",
        "2026-12-21T05:00",
        60,
        None,
        "conflicting overnight and weekday prices",
    ),
    ("easy-65", "2026-12-25T10:00", 300, 18.5, "holiday maximum"),
    ("easy-65", "2027-01-02T10:00", 300, 20, "approved weekend maximum"),
    ("easy-65", "2027-01-04T10:00", 300, 23.75, "5 x 4.75 weekday"),
    ("easy-65", "2027-01-02T18:30", 30, 11, "approved evening flat"),
    ("easy-63-3", "2027-01-01T10:00", 60, None, "unresolved future park rate"),
    ("easy-35", "2026-12-22T12:00", 60, None, "source hold"),
    ("rogers-987", "2026-12-22T18:00", 60, None, "event, unknown price"),
    (
        "precise-800-burrard-street",
        "2026-12-21T08:00",
        600,
        11,
        "early entry and exit at cutoff",
    ),
    (
        "precise-800-burrard-street",
        "2026-12-21T09:00",
        240,
        18.75,
        "too late for early price, 16 x 2.25 capped",
    ),
    ("precise-800-burrard-street", "2026-12-19T10:00", 120, 8.5, "Saturday ceiling"),
    (
        "precise-800-burrard-street",
        "2026-12-22T10:00",
        16,
        4.5,
        "2 started quarter hours",
    ),
    ("precise-park-place", "2026-12-25T18:30", 60, 5.25, "holiday flat"),
    ("precise-park-place", "2026-12-25T10:00", 90, 8.75, "holiday 3 x 3 with cap"),
    ("precise-park-place", "2026-12-21T10:00", 60, 8.5, "2 x 4.25"),
    (
        "precise-1221-thurlow-street",
        "2026-12-22T10:00",
        61,
        5,
        "3 first hour + 2 extra unit",
    ),
    ("precise-1221-thurlow-street", "2026-12-22T10:00", 1, 3, "first hour minimum"),
    ("precise-dennys-on-davie", "2026-12-22T10:00", 241, None, "exceeds four hours"),
    ("easy-62", "2026-12-21T10:00", 240, 12.75, "winter day pass"),
    ("easy-62", "2026-07-08T10:00", 240, 17.75, "summer day pass"),
    ("easy-62", "2027-04-01T10:00", 240, 19.25, "2027 summer day pass"),
    ("easy-62", "2027-03-31T10:00", 240, 13.75, "2027 winter day pass"),
    ("easy-62", "2026-12-21T22:30", 60, None, "park closes at 23"),
    ("i1338", "2026-12-21T10:00", 120, 0, "benefit only, registered mall patron"),
    ("i1338", "2026-12-21T10:00", 121, None, "benefit only, exceeds two hours"),
    ("hotel-van", "2027-04-30T10:00", 60, None, "benefit only, expired"),
    (
        "easy-9",
        "2026-12-22T11:00",
        120,
        0,
        "benefit only, shopping and validation required",
    ),
    ("easy-9", "2026-12-28T11:00", 120, None, "benefit only, after promotion"),
]


def main(out):
    e = Engine()
    rows = []

    def record(key, t, n, rule, exp, actual, ids):
        delta = (
            round(actual - exp, 2) if actual is not None and exp is not None else None
        )
        rows.append(
            dict(
                test_id=f"C{len(rows) + 1:05d}",
                parking_id=key,
                arrival=t.isoformat(timespec="minutes"),
                duration_minutes=n,
                rule=rule,
                expected_cad=exp,
                application_cad=actual,
                difference_cad=delta,
                expected_action="withhold"
                if exp is None
                else "conditional"
                if rule.startswith("benefit")
                else "estimate",
                status="PASS" if exp == actual else "FAIL",
                source_ids=ids,
            )
        )

    for key, t, n, price, rule in CASES:
        stamp = datetime.fromisoformat(t)
        s = Stay(stamp, n, "event" if rule.startswith("event") else "regular")
        if rule.startswith("benefit"):
            o = next(r for r in e.offers if r["location_id"] == key)
            v = 0 if benefit(o, s, e.hours[key]) else None
            ids = o["offer_id"]
        else:
            machine = (
                next(
                    r
                    for r in e.stations
                    if r["purchase_check"] == "day_candidate"
                    and r["regular_car_check"] != "bus_area"
                )
                if key == "easy-62"
                else None
            )
            result = facility_estimate(
                e.locations[key], e.rates[key], e.hours[key], s, machine, e.board
            )
            v = result and result["estimated_total_cad"]
            ids = (
                " ".join(
                    (x["rate_id"] + " " + x.get("cap_rate_id", "")).strip()
                    for x in result["breakdown"]
                )
                if result
                else ""
            )
        record(key, stamp, n, rule, price, v, ids)
    tests = [
        ("12-22", h, n)
        for h, n in [
            ("00:00", 1),
            ("08:59", 1),
            ("08:59", 2),
            ("09:00", 1),
            ("09:00", 3),
            ("09:00", 120),
            ("09:00", 121),
            ("09:00", 180),
            ("09:00", 181),
            ("16:59", 121),
            ("17:30", 60),
            ("17:59", 3),
            ("18:00", 240),
            ("21:59", 2),
            ("22:00", 660),
            ("22:00", 661),
            ("23:59", 1440),
        ]
    ] + [
        ("12-19", "10:00", 180),
        ("12-20", "17:20", 120),
        ("12-25", "15:00", 180),
        ("12-31", "23:30", 601),
    ]
    for key, m in e.meters.items():
        if m["use_policy"] != "meter_estimate":
            continue
        for day, clock, n in tests:
            t = datetime.fromisoformat("2026-" + day + "T" + clock)
            value = meter_reference(m, t, n)
            res = meter_estimate(e.rates[key], Stay(t, n))
            got = res and res["estimated_total_cad"]
            ids = " ".join(x["rate_id"] for x in res["breakdown"]) if res else ""
            record(
                key,
                t,
                n,
                "Wide meter table, overlap by minute and paid limits, half up once",
                value,
                got,
                ids,
            )
    with (out / "PRICING_VALIDATION.csv").open("w", newline="") as f:
        w = csv.DictWriter(f, rows[0].keys())
        w.writeheader()
        w.writerows(rows)
    errors = [r for r in rows if r["status"] == "FAIL"]
    print(
        len(rows),
        len(errors),
        [
            (r["parking_id"], r["arrival"], r["expected_cad"], r["application_cad"])
            for r in errors[:8]
        ],
    )


if __name__ == "__main__":
    main(Path(sys.argv[1]))
