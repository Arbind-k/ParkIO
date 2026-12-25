"""Pedestrian estimates and unranked community reports for the compact map."""

import math
import unittest
from urllib.parse import parse_qs, urlsplit

from backend.community import eligible_prices, reddit_link, reports
from backend.geo import RoadNetwork, metres, SearchError
from backend.integrity import coordinates
from backend.search import Engine
from backend.shortlist import kilometres, walk_info
from backend.walking import WalkNetwork


def row(p):
    return dict(latitude=p[0], longitude=p[1])


def length(points):
    return sum(metres(a, b) for a, b in zip(points, points[1:]))


class WalkTests(unittest.TestCase):
    def setUp(self):
        self.a = (49.28, -123.12)
        self.b = (49.28, -123.118)
        self.c = (49.282, -123.118)
        self.d = (49.282, -123.12)
        self.e = (49.282, -123.121)
        self.roads = RoadNetwork(dict(
            nodes=[self.a, self.b, self.c, self.d, self.e],
            edges=[
                (0, 1, 1, 11, "A", "residential"),
                (1, 2, 1, 12, "B", "secondary"),
                (2, 3, 3, 13, "C", "trunk"),
                (3, 4, 3, 14, "D", "residential"),
                (0, 2, 3, 15, "E Viaduct", "primary"),
                (0, 3, 3, 16, "F", "primary_link"),
            ],
            turns=[(1, 11, 12, "no_left_turn")],
        ))
        self.graph = WalkNetwork(self.roads)

    def test_connected_streets_ignore_car_turns_without_diagonal_shortcut(self):
        routes = self.graph.to(self.a)
        expected = length([self.a, self.b, self.c])
        self.assertAlmostEqual(routes.measure(self.c), expected)
        self.assertAlmostEqual(self.graph.to(self.c).measure(self.a), expected)
        self.assertGreater(expected, metres(self.a, self.c))
        self.assertIsNone(routes.measure(self.d))
        self.assertEqual(len(self.roads.edges), 6)
        self.assertEqual(len(self.graph.graph.edges), 3)

    def test_one_way_segment_and_access_gaps(self):
        p, pin = (49.28006, -123.1186), (49.27992, -123.1197)
        w = self.graph.to(pin)
        item = walk_info(w, row(p))
        path = item["path"]
        self.assertEqual(len(path), 2)
        self.assertAlmostEqual(path[0][1], p[1])
        self.assertAlmostEqual(path[-1][1], pin[1])
        total = length([p, *path, pin])
        self.assertGreater(total, length(path))
        self.assertAlmostEqual(total, w.measure(p), places=5)
        self.assertEqual(kilometres(total), item["distance_km"])
        self.assertEqual(math.ceil(total/80), item["minutes"])
        self.assertIsNone(self.graph.to(pin, total-0.1).measure(p))
        self.assertIsNotNone(self.graph.to(pin, total+0.1).measure(p))

    def test_unmapped_and_disconnected_without_fake_distance(self):
        for p, pin in [(self.d, self.a), (self.a, (49.31, -123.12)),
                       ((49.31, -123.12), self.b)]:
            item = walk_info(self.graph.to(pin), row(p))
            self.assertEqual(item["basis"], "unavailable")
            self.assertNotIn("distance_km", item)
            self.assertNotIn("path", item)
            self.assertIn("travelmode=walking", item["directions_url"])

    def test_same_location_has_no_round_trip_to_the_road(self):
        p = (49.28008, -123.119)
        item = walk_info(self.graph.to(p), row(p))
        self.assertEqual((item["minutes"], item["distance_km"]), (0, 0))
        self.assertEqual(item["path"], [p, p])


class CommunityTests(unittest.TestCase):
    def test_source_domain(self):
        for url in ("https://redd.it/x", "https://www.reddit.com/r/askvan/comments/abc"):
            self.assertTrue(reddit_link({"source_url": url}))
        for url in ("https://reddit.com.example/a", "https://notreddit.com/",
                    "https://reddit.com@other.org/", "javascript:alert(1)", None):
            self.assertFalse(reddit_link({"source_url": url}))

    def test_only_exact_unambiguous_paid_totals(self):
        base = dict(estimated_total_cad=8, location_id="x")
        for paid in ([], [base, base], [dict(base, station_id="a")],
                     [dict(base, estimated_total_cad=None)], [dict(base, estimated_total_cad=0)]):
            self.assertIsNone(eligible_prices({"paid": paid}).get("x"))
        self.assertEqual(eligible_prices({"paid": [base]})["x"], base)

    def test_lead_never_creates_a_discount_or_an_event_price(self):
        r = dict(source_url="https://www.reddit.com/r/askvan/comments/abc/",
                 address="100 Example", lead_id="5", _related="x", _range_m=40,
                 reported_terms="Free for everyone")
        price = dict(estimated_total_cad=7, location_id="x", event_sensitive=True)
        bins = dict(paid=[price], community_tips=[r,dict(r,lead_id="6")])
        self.assertEqual(reports(bins, dict(include_tips=True), 5), [(r, price)])
        self.assertEqual(reports(bins, dict(include_tips=True, event="event"), 5), [(r, None)])
        self.assertFalse(reports(bins, dict(include_tips=False), 5))


class WalkMapTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.e = Engine()

    def search(self, venue="BC Place", **settings):
        query = {"view": "compact", "arrival": "2026-12-25T14:30", "duration_minutes": 120}
        if venue:
            query["address"] = venue
        return self.e.search({**query, **settings})

    def check_link(self, r, pin):
        link = urlsplit(r["walk"]["directions_url"])
        qs = parse_qs(link.query)
        self.assertEqual(link.hostname, "www.google.com")
        self.assertEqual(qs["travelmode"], ["walking"])
        for key, point in (("origin", coordinates(r)), ("destination", pin)):
            self.assertLess(metres(tuple(map(float, qs[key][0].split(","))), point), .02)

    def test_distances_and_directions_for_each_numbered_option(self):
        for venue in ("Rogers Arena", "BC Place"):
            result = self.search(venue, arrival="2026-12-25T22:00")
            pin = coordinates(result["destination"])
            self.assertEqual(len(result["options"]), 7)
            for r in result["options"]:
                self.check_link(r, pin)
                walk = r["walk"]
                self.assertEqual(walk["basis"], "street_estimate")
                total = length([coordinates(r), *walk["path"], pin])
                self.assertEqual(kilometres(total), walk["distance_km"])
                self.assertEqual(math.ceil(total / 80), walk["minutes"])
                self.assertGreaterEqual(total + .1, metres(coordinates(r), pin))

    def test_walk_radius_and_sort_before_cutoff(self):
        data = self.search(sort="walk", radius_km=.50)
        self.assertTrue(data["options"])
        self.assertEqual(data["distance_basis"], "walk_to_pin")
        pin = coordinates(data["destination"])
        actual = []
        for r in data["options"]:
            total = length([coordinates(r), *r["walk"]["path"], pin])
            self.assertEqual(r["distance_km"], r["walk"]["distance_km"])
            self.assertLessEqual(total, 500.01)
            actual.append(total)
        self.assertEqual(actual, sorted(actual))
        # Compare to every matching facility, including those outside the
        # default five. Use the same physical address deduplication as the map.
        all_rows = self.e.compare_all(dict(address="BC Place", arrival=data["arrival"],
                                           radius_km=12))["paid"]
        walks = self.e.walking.to(pin, 500, "BC Place")
        distances = [walks.measure(coordinates(r)) for r in all_rows]
        self.assertAlmostEqual(min(d for d in distances if d is not None), actual[0], places=2)

    def test_pin_and_alternate_sorts_preserve_walk(self):
        for sort in ("drive", "cheapest"):
            pos = (49.281063, -123.1242888)
            result = self.search(None, lat=pos[0], lng=pos[1], sort=sort)
            self.assertTrue(result["options"])
            for r in result["options"]:
                self.check_link(r, pos)
                self.assertIn("minutes", r["walk"])

    def test_reddit_when_no_waived_meters(self):
        data = self.search("Rogers Arena")
        self.assertFalse(any(r["status"] == "waived" for r in data["options"]))
        reports = data["reddit"]
        self.assertTrue(1 <= len(reports) <= 5)
        self.assertEqual(len({r["address"] for r in reports}), len(reports))
        self.assertTrue(any(r.get("quote") for r in reports))
        self.assertTrue(any(r.get("offers") for r in reports))
        for r in reports:
            self.assertTrue(reddit_link(r))
            self.check_link(r, coordinates(data["destination"]))
            self.assertNotIn("estimated_total_cad", r)
            self.assertNotIn("status", r)
            self.assertNotIn("_related", r)
            if "quote" in r:
                q = r["quote"]
                self.assertGreater(q["total_cad"], 0)
                for o in data["options"]:
                    if o["location_id"] == q["location_id"]:
                        self.assertEqual(q["total_cad"], o["estimated_total_cad"])
        self.assertFalse(any(reddit_link(t) for t in data.get("tips", [])))

    def test_no_unearned_free_offer_or_event_discount(self):
        data = self.search(event="event")
        self.assertTrue(data["event_parking"])
        for t in data["reddit"]:
            self.assertNotIn("offers", t)
            self.assertFalse(t.get("quote", {}).get("event_sensitive"))
        long_stay = self.search(duration_minutes=240)
        for t in long_stay.get("reddit", []):
            for benefit in t.get("offers", []):
                self.assertGreaterEqual(benefit.get("limit_minutes", 240), 240)

    def test_hidden_empty_sections_and_legacy_api(self):
        disabled = self.search(include_tips=False)
        self.assertNotIn("reddit", disabled)
        self.assertNotIn("tips", disabled)
        self.assertNotIn("reddit", self.search(radius_km=.01))
        legacy = self.e.search(dict(address="BC Place", arrival="2026-12-25T14:30"))
        self.assertNotIn("reddit", legacy)
        self.assertFalse(any("walk" in r for r in legacy["paid"]))
        with self.assertRaises(SearchError):
            self.e.search(dict(address="BC Place", arrival="2026-12-25T14:30", sort="walk"))


if __name__ == "__main__":
    unittest.main()
