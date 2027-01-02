"""Integration checks over the bundled inventory and graph."""

from copy import deepcopy
from datetime import datetime
import json
import math
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from backend import BASE, events
from backend.geo import SearchError, metres
from backend.integrity import coordinates
from backend.inventory import export_folders
from backend.search import Engine
from test_snapshot import QUERY


class SearchTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.engine = Engine()
        clock = patch("backend.planner.local_now", return_value=datetime(2027, 1, 1, 12))
        clock.start()
        cls.addClassCleanup(clock.stop)

    def plan(self, **changes):
        return self.engine.search({**QUERY, "view": "planner", **changes})

    def test_sources_and_ambiguous_landmark(self):
        for text, source in [("350 W Georgia St", "City address"),
                             ("Burrard & Robson", "intersection"), ("BC Place", "landmark")]:
            with self.subTest(text=text):
                self.assertEqual(self.plan(address=text)["destination"]["source"], source)
        with self.assertRaises(SearchError) as caught:
            self.plan(address="Vancouver Convention Centre")
        self.assertEqual(caught.exception.status, 409)
        self.assertGreaterEqual(len(caught.exception.choices), 2)

    def test_pin_and_coverage(self):
        result = self.engine.search(dict(lat=49.277919, lng=-123.109019, arrival=QUERY["arrival"]))
        self.assertEqual(result["origin"]["source"], "pin")
        self.assertFalse(result["live_availability"])
        with self.assertRaises(SearchError) as caught:
            self.engine.search(dict(latitude=49, longitude=-123, arrival=QUERY["arrival"]))
        self.assertEqual(caught.exception.status, 422)

    def test_empty_radius(self):
        plan = self.plan(radius_km=.01)
        self.assertEqual((plan["total"], plan["options"], plan["recommendations"]), (0, [], {}))
        self.assertEqual(plan["availability"], {"status": "unavailable", "probability": None})

    def test_inclusive_unrounded_radius(self):
        origin, _ = self.engine.origin(QUERY)
        target = self.engine.locations["cov-280613"]
        radius = metres(coordinates(origin), coordinates(target)) / 1000
        at = self.plan(radius_km=radius)
        self.assertIn("cov-280613", [o["id"] for o in at["options"]])
        self.assertEqual(self.plan(radius_km=radius - 1e-9)["options"], [])

    def test_sorts_and_route_basis(self):
        for view, orders in [(None, ("cheapest", "nearest")),
                             ("compact", ("walk", "nearest", "cheapest", "drive")),
                             ("planner", ("value", "nearest", "walk", "cheapest", "drive"))]:
            for order in orders:
                with self.subTest(view=view, sort=order):
                    query = dict(QUERY, sort=order)
                    if view:
                        query["view"] = view
                    result = self.engine.search(query)
                    self.assertEqual(result["sort"], order)
                    if view:
                        expected = {"drive": "drive_from_pin", "walk": "walk_to_pin"}
                        self.assertEqual(result["distance_basis"], expected.get(order, "straight_line_from_pin"))
                        self.assertTrue(result["options"])

    def test_driver_independent_of_destination_drive_and_walk(self):
        driver = dict(latitude=49.282, longitude=-123.12)
        first = self.plan(driver=driver)["options"][0]
        self.assertTrue(first["driver_path"])
        self.assertTrue(first["walk"]["path"])
        self.assertNotEqual(first["driver_m"], first["drive_m"])
        self.assertNotEqual(first["straight_line_m"], first["walk"]["metres"])
        without = self.plan()["options"][0]
        self.assertNotIn("driver_path", without)
        self.assertEqual(first["road_path"], without["road_path"])

    def test_no_walk_is_not_a_drive(self):
        walks = self.engine.walking.to((49.277919, -123.109019), 1)
        info = walks.describe(self.engine.locations["i1888"])
        self.assertEqual(info["basis"], "unavailable")
        self.assertNotIn("minutes", info)
        self.assertNotIn("path", info)

    def test_global_winners_and_value_paging(self):
        a, b = self.plan(), self.plan(offset=10)
        self.assertEqual(b["offset"], 10)
        self.assertEqual(a["recommendations"], b["recommendations"])
        self.assertEqual(len(set(item["id"] for item in a["options"] + b["options"])), 20)
        self.assertNotIn("i1888", [item["id"] for item in b["options"]])
        self.assertTrue(any(item["budget_pick"] for item in a["options"]))
        focused = self.plan(focus=b["options"][3]["id"])
        self.assertEqual(b["options"], focused["options"])
        self.assertEqual(a["heat"], b["heat"])

    def test_station_keys_and_unique_inventory(self):
        keys = [(key, station["station_id"] if station else None)
                for key, station, _ in self.engine.options]
        self.assertEqual(len(keys), len(set(keys)))
        self.assertEqual(len(self.engine.unmatched_meters), 6)
        plan = self.plan(address="Stanley Park", radius_km=3, focus="easy-62~PP01")
        station = next(o for o in plan["options"] if o["id"] == "easy-62~PP01")
        self.assertEqual((station["location_id"], station["station_id"]), ("easy-62", "PP01"))
        for _, record, _ in self.engine.options:
            if record:
                self.assertNotIn(record["purchase_check"], ("closure", "disputed"))
                self.assertNotEqual(record["regular_car_check"], "bus_area")

    def test_budget_limits_and_private_inventory(self):
        self.assertEqual(self.plan(filters={"budget": 2})["options"][0]["id"], "i1888")
        self.assertEqual(self.plan(filters={"budget": 2, "under": True})["total"], 0)
        private = self.plan(filters={"type": "private"})["options"]
        self.assertTrue(private)
        self.assertTrue(all(row["private_site"] for row in private))
        filtered = self.plan(filters={"walk_minutes": 8, "walk_metres": 520})["options"]
        self.assertTrue(filtered)
        self.assertTrue(all(o["walk"]["metres"] <= 520 for o in filtered))

    def test_private_lots_rank_their_own_pool_and_use_walking_preference(self):
        query = dict(address="Vancouver Art Gallery", filters={"type": "private"})
        plan = self.plan(**query)
        cheap = self.plan(**query, sort="cheapest")
        longer_walk = self.plan(**query, minutes_per_dollar=10)
        self.assertEqual(plan["recommendations"], cheap["recommendations"])
        best, lowest = plan["options"][0], cheap["options"][0]
        self.assertEqual((best["id"], lowest["id"]), ("i695", "i563"))
        self.assertGreater(best["estimated_total_cad"], lowest["estimated_total_cad"])
        self.assertLess(best["walk"]["minutes"], lowest["walk"]["minutes"])
        self.assertEqual(longer_walk["options"][0]["id"], lowest["id"])
        costs = [row["estimated_total_cad"] for row in cheap["options"]]
        self.assertEqual(costs, sorted(costs))
        for row in plan["options"]:
            self.assertIn(row["parking_type"], ("lot", "parkade"))
            self.assertTrue(row["private_site"])
            self.assertFalse(row["limited_access"])
            self.assertIsNone(row["availability"]["probability"])
            self.assertTrue(row["walk"]["path"])
        self.assertEqual(best["capacity_reported"], 605)
        self.assertEqual(lowest["capacity_reported"], 13)
        unreported = next(o for o in plan["options"] if o["id"].startswith("precise-the-post"))
        self.assertNotIn("capacity_reported", unreported)

    def test_private_lots_respect_limits_and_never_substitute_meters(self):
        filtered = self.plan(filters={"type": "private", "budget": 6, "walk_minutes": 8})
        self.assertEqual([o["id"] for o in filtered["options"]], ["i563"])
        self.assertNotIn("free_later", filtered)
        self.assertEqual([point[-1] for point in filtered["heat"]], ["i563"])
        empty = self.plan(filters={"type": "private", "budget": 2})
        self.assertEqual((empty["options"], empty["recommendations"], empty["heat"]), ([], {}, []))
        lots = self.plan(filters={"type": "lot", "budget": 2})
        self.assertEqual(lots["options"][0]["id"], "i1888")
        meters = self.plan(filters={"type": "street", "card": True})
        self.assertTrue(meters["options"])
        self.assertTrue(all(o["credit_card"] and o["parking_type"] == "street"
                            and "capacity_reported" not in o for o in meters["options"]))

    def test_event_actions_and_alternative_stays(self):
        data = [{"venue": "Rogers Arena", "name": "Fixture", "source": "https://example.org/game",
                 "start": "2027-01-15T18:00", "end": "2027-01-15T19:00",
                 "updated": "2027-01-02T00:00", "closed_ids": ["i1888"],
                 "event_rate_ids": ["cov-280613"]}]
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "events.json"
            path.write_text(json.dumps(data))
            calendar = events.load(path, self.engine)
        with patch.object(self.engine, "calendar", calendar):
            plan = self.plan(focus="cov-280613")
            self.assertNotIn("i1888", [point[-1] for point in plan["heat"]])
            self.assertNotIn("i1888", [r["id"] for r in plan["recommendations"].values()])
            row = next(o for o in plan["options"] if o["id"] == "cov-280613")
            self.assertIsNone(row["estimated_total_cad"])
            curve = {p["offset"]: p["total"] for p in row["alternatives"]}
            self.assertIsNone(curve[0])
            self.assertIsNotNone(curve[60])
            self.assertEqual(plan["events"][0]["name"], "Fixture")

    def test_later_waiver_checked_before_current_price(self):
        plan = self.plan(arrival="2027-01-15T21:58", filters={"budget": 0})
        self.assertEqual(plan["total"], 0)
        future = plan["free_later"]
        self.assertEqual(future["wait_minutes"], 2)
        later = self.plan(arrival=future["arrival"], focus=future["id"], filters={"budget": 0})
        row = next(o for o in later["options"] if o["id"] == future["id"])
        self.assertEqual((row["status"], row["estimated_total_cad"]), ("waived", 0))

    def test_unverified_and_conditional_are_separate(self):
        result = self.engine.search(dict(QUERY, address="189 Davie St", duration_minutes=45, radius_km=4))
        self.assertTrue(result["conditional_free"])
        self.assertTrue(result["community_tips"])
        for group in ("conditional_free", "community_tips"):
            self.assertTrue(all(o["estimated_total_cad"] is None for o in result[group]))
        self.assertTrue(all(not o["use_for_ranking"] for o in result["community_tips"]))
        self.assertTrue(all(o["estimated_total_cad"] > 0 for o in result["paid"]))

    def test_uncapped_is_offline_only(self):
        q = dict(QUERY, limit=1)
        page, all_rows = self.engine.search(q), self.engine.compare_all(q)
        self.assertEqual(page["counts"], all_rows["counts"])
        self.assertEqual(page["best"], all_rows["best"])
        self.assertEqual(len(page["paid"]), 1)
        self.assertEqual(len(all_rows["paid"]), all_rows["counts"]["paid"])
        with self.assertRaises(SearchError):
            self.engine.search(dict(q, uncapped=True))

    def test_request_and_nested_response_isolation(self):
        query = dict(QUERY, view="planner", filters={"known_price": True},
                     driver={"latitude": 49.282, "longitude": -123.12})
        original = deepcopy(query)
        result = self.engine.search(query)
        result.pop("calculation_ms")
        baseline = deepcopy(result)
        first = result["options"][0]
        first["details"]["warnings"].append("modified")
        first["details"]["charges"][0]["amount_cad"] = -1
        first["walk"]["path"].clear()
        first["driver_path"].clear()
        first["road_path"].clear()
        result["filters"].clear()
        result["heat"][0][0] = -1
        again = self.engine.search(query)
        again.pop("calculation_ms")
        self.assertEqual(query, original)
        self.assertEqual(again, baseline)
        full = self.engine.search(QUERY)
        baseline = deepcopy(full)
        full["paid"][0]["breakdown"][0].clear()
        full["paid"][0]["tariffs"].clear()
        full["best"]["cheapest_paid"]["warnings"].clear()
        self.assertEqual(self.engine.search(QUERY), baseline)
        self.assertNotIn('"_tax"', json.dumps(full))

    def test_invalid_requests(self):
        cases = [[], dict(QUERY, limit=True), dict(QUERY, radius_km=math.nan),
                 dict(QUERY, view="planner", filters={"budget": 1.234}),
                 dict(QUERY, view="planner", filters={"under": True}),
                 dict(QUERY, view="planner", driver={"latitude": 49}),
                 dict(QUERY, view="compact", sort="value"), dict(QUERY, view="full"),
                 dict(QUERY, lat=49, lon=-123), dict(QUERY, include_tips=1)]
        for query in cases:
            with self.subTest(query=query), self.assertRaises(SearchError):
                self.engine.search(query)

    def test_legacy_export_is_not_mixed_with_flat_files(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            clean = root / "01_Cleaned_Data"
            review = root / "05_Manual_Review"
            history = root / "07_Historical_Data"
            for directory in (clean, review, history):
                directory.mkdir()
            for file in BASE.glob("*.csv"):
                folder = {"research_leads.csv": review, "park_board_2027.csv": history}.get(file.name, clean)
                (folder / file.name).write_bytes(file.read_bytes())
            legacy = Engine(root)
            self.assertEqual(legacy.search(QUERY), self.engine.search(QUERY))
            (root / "parking_locations.csv").touch()
            self.assertEqual(export_folders(root), (root, root, root))
            with self.assertRaisesRegex(ValueError, "parking_locations"):
                Engine(root)
