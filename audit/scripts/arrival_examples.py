"""Check the suggested window against an actual delayed search at both sample pins."""

import json
import sys
from datetime import datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path.cwd()))
from backend.search import Engine


def run(out):
    out.mkdir(parents=True, exist_ok=True)
    e = Engine()
    rows = []
    for pin, y, x in [
        ("Expo", 49.2785261, -123.1066242),
        ("Taylor", 49.2797802, -123.1060926),
    ]:
        cutoff = datetime(2026, 12, 22, 22)
        q = dict(lat=y, lon=x, duration_minutes=120, radius_km=1.5, limit=8)
        later = e.compare_all(dict(q, arrival=cutoff.isoformat(timespec="minutes")))
        waived = {v["location_id"]: v for v in later["no_meter_fee"]}
        assert not later["free_later"] and not later["check_price"]
        for n in range(1, 32):
            start = (cutoff - timedelta(minutes=n)).isoformat(timespec="minutes")
            result = e.compare_all(dict(q, arrival=start))
            offer = result["free_later"]
            assert not result["no_meter_fee"]
            assert all(
                x["estimated_total_cad"] is not None and x["estimated_total_cad"] > 0
                for x in result["paid"]
            )
            assert all(x["estimated_total_cad"] is None for x in result["check_price"])
            if n <= 30:
                assert (
                    offer["wait_minutes"] == n and offer["arrival"] == later["arrival"]
                )
                assert offer["departure"] == later["departure"] == "2026-12-23T00:00"
                assert offer["count"] == len(waived)
                for r in offer["examples"]:
                    assert all(
                        waived[r["location_id"]][key] == value
                        for key, value in r.items()
                    )
            else:
                assert offer is None
            row = next(
                t for t in result["check_price"] if t.get("payment_zone") == "67231"
            )
            assert row["meter_payment"]["paid_minutes"] == n
            after = waived[row["location_id"]]
            assert (
                row["road_path"] == after["road_path"]
                and after["estimated_total_cad"] == 0
            )
            rows.append(
                dict(
                    pin=pin,
                    latitude=y,
                    longitude=x,
                    arrival=start,
                    counts=result["counts"],
                    taylor=dict(
                        address=row["address"],
                        zone=row["payment_zone"],
                        drive_km=row["driving_km"],
                        paid_minutes=n,
                        price=row["estimated_total_cad"],
                        price_at_2200=after["estimated_total_cad"],
                    ),
                    free_later=offer,
                )
            )
    (out / "arrival_examples.json").write_text(json.dumps(rows, indent=2) + "\n")
    print("Passed", len(rows), "arrival checks")


if __name__ == "__main__":
    run(Path(sys.argv[1]))
