"""Contract tests for the uploaded December 2026 Vancouver data."""

import unittest
from datetime import datetime
from unittest.mock import patch

from backend.search import Engine

QUERY = dict(address="Rogers Arena", arrival="2027-01-15T18:00",
             duration_minutes=120, radius_km=1.5)


class SnapshotTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.engine = Engine()

    def test_full_default(self):
        full = self.engine.search(QUERY)
        self.assertEqual(full["sort"], "cheapest")
        self.assertEqual(full["counts"]["paid"], 188)
        self.assertEqual(len(full["paid"]), 5)
        winner = full["best"]["cheapest_paid"]
        self.assertEqual(winner["location_id"], "i1888")
        self.assertEqual(winner["estimated_total_cad"], 2.0)

    def test_compact_default(self):
        compact = self.engine.search(dict(QUERY, view="compact"))
        self.assertEqual(compact["sort"], "nearest")
        self.assertEqual(len(compact["options"]), 5)
        first = compact["options"][0]
        self.assertEqual(first["location_id"], "cov-280613")
        self.assertEqual((first["distance_km"], first["driving_km"]), (0.06, 1.7))

    @patch("backend.planner.local_now", return_value=datetime(2027, 1, 1, 12))
    def test_planner_default(self, _now):
        plan = self.engine.search(dict(QUERY, view="planner"))
        self.assertEqual(plan["sort"], "value")
        self.assertEqual((plan["eligible_records"], plan["total"], len(plan["options"])),
                         (440, 235, 10))
        self.assertEqual(plan["recommendations"]["Best Value"]["id"], "i1888")
        self.assertEqual(plan["recommendations"]["Closest"]["id"], "cov-280613")
