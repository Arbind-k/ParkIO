"""Frozen requests and verified constraints from the supplied archive."""
from datetime import datetime
import json
from pathlib import Path
import unittest

from backend.clock import Stay, validate_interval
from backend.search import Engine
from backend.restrictions import interval_conflicts, clearance_m


class Regression(unittest.TestCase):
    def test_six_compact_contracts(self):
        engine = Engine()
        fixtures = sorted(Path("verification/before").glob("case*.json"))
        self.assertEqual(len(fixtures), 6)
        # Historical fixtures predate the bundled community data. Keep their
        # full pricing/routing contract and check tips against the supplied build.
        tips = json.loads((Path(__file__).parent / "fixtures/compact_tips.json").read_text())
        self.assertEqual(set(tips), {p.name for p in fixtures})
        for path in fixtures:
            record = json.loads(path.read_text())
            new = json.loads(json.dumps(engine.search(record["request"])))
            old = record["response"] | {"tips": tips[path.name]}
            for result in (old, new):
                del result["calculation_ms"]
            self.assertEqual(new, old, path.name)

    def test_interval_edges_and_overnight(self):
        def conflicts(clock, n=60, **changes):
            rule = dict(restriction="PM rush", days="Mon-Fri", start_local="15:00", end_local="18:00")
            return interval_conflicts([rule | changes], Stay(datetime.fromisoformat(clock), n))
        self.assertFalse(conflicts("2026-12-28T14:00"))
        self.assertFalse(conflicts("2026-12-28T18:00"))
        self.assertEqual(conflicts("2026-12-28T14:30")[0]["begins"], "15:00")
        self.assertTrue(conflicts("2026-12-26T01:30", start_local="22:00", end_local="02:00"))
        self.assertEqual(conflicts("2026-12-27T15:30", days="verify posted days")[0]["status"], "check_days")
        self.assertFalse(conflicts("2026-12-27T15:30"))

    def test_invalid_civil_times(self):
        for stamp in ("2026-03-08T02:01", "2024-11-03T01:30", "2026-03-08T01:00"):
            with self.assertRaises(ValueError):
                validate_interval(datetime.fromisoformat(stamp),60)

    def test_legacy_time_zone_snapshot(self):
        from zoneinfo import ZoneInfo
        from datetime import timezone
        from backend.clock import _SnapshotZone, VAN
        legacy = _SnapshotZone(ZoneInfo("America/Los_Angeles"))
        for day in ("2026-02-04", "2026-03-08", "2026-12-01", "2027-11-30"):
            utc = datetime.fromisoformat(day+"T12:00").replace(tzinfo=timezone.utc)
            self.assertEqual(utc.astimezone(legacy).isoformat(),utc.astimezone(VAN).isoformat())

    def test_height_requires_evidence(self):
        self.assertEqual(clearance_m("Height 6 ft 8 in"), 2.032)
        self.assertEqual(clearance_m("""clearance 7'-6" """), 2.286)
        self.assertIsNone(clearance_m("lower clearance in some parts"))
        self.assertIsNone(clearance_m("height 6' at driveway or 7' at alley"))
