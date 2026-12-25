"""Desktop and mobile share this API. Run from the ParkIO repository root."""

import json
import threading
import unittest
from datetime import datetime
from http.client import HTTPConnection

from backend.geo import SearchError, metres
from backend.search import Engine
from backend.server import make_server
from backend.shortlist import address_key, kilometres, pick


def candidate(i, price, distance, *, address=None, basis="manual_comparison"):
    return dict(
        address=address or f"{i} Example St, Vancouver, BC",
        location_id=str(i),
        estimated_total_cad=price,
        price_basis=basis,
        _range_m=distance,
        _distance=distance + 10,
    )


def choose(sort="nearest", limit=5, include_tips=True, **groups):
    bins = dict(paid=[], no_meter_fee=[], check_price=[], event_rates=[],
                conditional_free=[], community_tips=[])
    bins.update(groups)
    return pick(bins, dict(limit=limit, sort=sort, include_tips=include_tips))


class RankingTests(unittest.TestCase):
    def test_no_rounding_before_price_or_distance_tiebreak(self):
        self.assertEqual(kilometres(1496), 1.50)
        self.assertEqual(kilometres(125), 0.13)
        far = candidate(1, 4, 123.9)
        near = candidate(2, 4, 123.1)
        cheap = candidate(3, 2, 140)
        rows = [far, near, cheap]
        self.assertEqual(choose(paid=rows)[0], [near, far, cheap])
        self.assertEqual(choose("cheapest", paid=rows)[0], [cheap, near, far])

    def test_dedupe_before_limit(self):
        rows = [candidate(i, 2, i, address="100 Main Street") for i in range(1, 9)]
        rows += [candidate(i, 3, i) for i in range(10, 22)]
        spots, _ = choose(limit=20, paid=rows)
        self.assertEqual(len(spots), 5)
        self.assertEqual(len(set(map(address_key, spots))), 5)
        self.assertEqual(spots[0]["location_id"], "1")

    def test_full_stay_waiver_only(self):
        paid = [candidate(i, 4, i) for i in range(1, 10)]
        zero = [candidate(i, 0, i, basis="off_hours_only") for i in range(11, 18)]
        unknown = candidate(30, None, 1)
        invalid = [candidate(40, 0, 2, basis="conditions_only"), unknown]
        spots, _ = choose("cheapest", paid=paid, no_meter_fee=invalid + zero)
        self.assertEqual(spots, zero[:2] + paid[:5])
        self.assertNotIn(unknown, spots)

    def test_confirm_price_only_when_no_quote(self):
        unpriced = [candidate(i, None, i) for i in (30, 15, 4)]
        spots, _ = choose("cheapest", check_price=unpriced)
        self.assertEqual(spots, unpriced[::-1])
        paid = [candidate(25, 10, 25)]
        self.assertEqual(choose(paid=paid, check_price=unpriced)[0], paid)

    def test_tips_are_separate_and_deduplicated(self):
        benefit = candidate(9, None, 30, basis="conditions_only")
        local = [candidate(i, None, 10*i, basis="unranked_tip") for i in range(1, 10)]
        groups = dict(conditional_free=[benefit], community_tips=local)
        spots, tips = choose(**groups)
        self.assertFalse(spots)
        self.assertEqual(len(tips), 5)
        self.assertIn(benefit, tips)
        self.assertNotIn(local[-1], tips)
        self.assertEqual(choose(include_tips=False, **groups), ([], []))


class MapApiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.engine = Engine()

    def search(self, place="Rogers Arena", at="14:30", **changes):
        where = dict(address=place) if isinstance(place, str) else place
        return self.engine.search(dict(
            view="compact", arrival="2026-12-25T" + at, **where, **changes
        ))

    def test_two_venues_and_pin(self):
        for name in ("Rogers Arena", "BC Place"):
            result = self.search(name)
            dest = result["destination"]
            self.assertEqual(dest["label"], name)
            rows = result["options"]
            self.assertEqual(len(rows), 5)
            self.assertTrue(all(r["status"] == "paid" for r in rows))
            self.assertNotIn("no_meter_fee", result)
            self.assertNotIn("counts", result)
            self.assertNotIn("free_later", result)
            self.assertLessEqual(len(result.get("tips", [])), 5)
            pin = (dest["latitude"], dest["longitude"])
            distances = [
                metres(pin, (r["latitude"], r["longitude"])) for r in rows
            ]
            self.assertEqual(distances, sorted(distances))
            self.assertEqual([kilometres(m) for m in distances],
                             [r["distance_km"] for r in rows])
            by_pin = self.search(dict(lat=pin[0], lng=pin[1]))
            self.assertEqual([r["location_id"] for r in rows],
                             [r["location_id"] for r in by_pin["options"]])

    def test_price_order_and_charges(self):
        result = self.search("1150 Barclay St", duration_minutes=480, sort="cheapest")
        self.assertEqual(result["departure"], "2026-12-25T22:30")
        amounts = [r["estimated_total_cad"] for r in result["options"]]
        self.assertGreater(len(amounts), 0)
        self.assertEqual(amounts, sorted(amounts))
        for row in result["options"]:
            parts = row["details"]["charges"]
            self.assertAlmostEqual(sum(p["amount_cad"] for p in parts),
                                   row["estimated_total_cad"])

    def test_wait_rechecks_whole_stay(self):
        original = self.search("BC Place", "21:45")
        self.assertFalse(any(r["status"] == "waived" for r in original["options"]))
        delay = original["free_later"]
        self.assertEqual(delay["wait_minutes"], 15)
        self.assertEqual(delay["arrival"], "2026-12-25T22:00")
        self.assertEqual(delay["departure"], "2026-12-26T00:00")
        after = self.search("BC Place", "22:00", sort="cheapest")
        self.assertEqual(len(after["options"]), 7)
        self.assertEqual([r["status"] for r in after["options"]],
                         ["waived"] * 2 + ["paid"] * 5)
        self.assertNotIn("free_later", after)
        self.assertNotIn("free_later", self.search(at="21:45", duration_minutes=720))
        mixed = self.search(at="08:30")
        self.assertFalse(any(r["status"] == "waived" for r in mixed["options"]))

    def test_later_estimate_preserves_duration(self):
        result = self.search("BC Place", "17:35", duration_minutes=120)
        found = False
        for row in result["options"]:
            later = row.get("later")
            if not later:
                continue
            found = True
            self.assertGreater(later["wait_minutes"], 0)
            self.assertGreater(later["savings_cad"], 0)
            self.assertAlmostEqual(row["estimated_total_cad"] - later["savings_cad"],
                                   later["estimated_total_cad"])
            new = self.engine.compare_all(dict(
                address="BC Place", radius_km=12, duration_minutes=120,
                arrival="2026-12-25T" + later["arrive_at"],
            ))
            target = next(
                spot for spot in new["paid"] + new["no_meter_fee"]
                if spot["location_id"] == row["location_id"]
            )
            self.assertEqual(target["estimated_total_cad"], later["estimated_total_cad"])
        self.assertTrue(found)

    def test_event_and_price_safety(self):
        event = self.search("Rogers Arena", "17:00", event="event")
        self.assertFalse(any(r.get("event_sensitive") for r in event["options"]))
        for row in event["options"]:
            if row["status"] == "confirm":
                self.assertIsNone(row["estimated_total_cad"])
            else:
                self.assertGreater(row["estimated_total_cad"], 0)
        self.assertFalse(any("estimated_total_cad" in r for r in event.get("tips", [])))

    def test_drive_limit_and_no_match(self):
        result = self.search("BC Place", sort="drive", radius_km=0.5, include_tips=False)
        self.assertNotIn("tips", result)
        self.assertEqual(result["distance_basis"], "drive_from_pin")
        self.assertTrue(result["options"])
        for row in result["options"]:
            path = row["road_path"]
            length = sum(metres(p, q) for p, q in zip(path, path[1:]))
            self.assertAlmostEqual(row["distance_km"], length / 1000, delta=0.00501)
            self.assertLessEqual(length, 500.01)
        result = self.search("BC Place", radius_km=0.01)
        self.assertEqual(result["options"], [])
        self.assertNotIn("tips", result)

    def test_detailed_search_and_aliases(self):
        result = self.engine.search({"address": "Rogers Arena", "arrival": "2026-12-22T10:00"})
        self.assertIn("best", result)
        self.assertIn("paid", result)
        self.assertNotIn("options", result)
        for name, target in [("Rogers Stadium", "Rogers Arena"), ("BC Place Stadium", "BC Place")]:
            self.assertEqual(self.engine.places.resolve(name)["label"], target)
        with self.assertRaises(SearchError):
            self.search(sort="unsupported")
        with self.assertRaises(SearchError):
            self.search(include_tips="true")

    def test_http_map_response(self):
        with make_server(self.engine, port=0) as app:
            thread = threading.Thread(target=app.serve_forever, daemon=True)
            thread.start()
            conn = HTTPConnection("127.0.0.1", app.server_port, timeout=10)
            try:
                body = dict(view="compact", address="BC Place", arrival="2026-12-22T10:00")
                conn.request("POST", "/api/search", json.dumps(body),
                             {"Content-Type": "application/json"})
                response = conn.getresponse()
                self.assertEqual(response.status, 200)
                result = json.loads(response.read())
                self.assertGreaterEqual(result["calculation_ms"], 0)
                self.assertEqual(len(result["options"]), 5)
                self.assertEqual(result["destination"]["label"], "BC Place")
            finally:
                conn.close()
                app.shutdown()
                thread.join(2)


if __name__ == "__main__":
    unittest.main()
