import json
import unittest
from datetime import datetime
from pathlib import Path
from tempfile import TemporaryDirectory

from backend import ranking, events, planner
from backend.geo import SearchError
from backend.search import Engine
from backend.clock import Stay
from backend.restrictions import interval_conflicts


def choice(k, cost, walk, **extra):
    return dict(id=k, cost=cost, walk=walk, straight=walk*50, range=walk*50, **extra)


class Scores(unittest.TestCase):
    def test_default_balanced_ties(self):
        options = [choice(k, 5, 1) for k in ("b", "a")] + [choice("z", 999999, 2)]
        rows, effective, winners = ranking.rank(options, ranking.weights("balanced"))
        self.assertEqual(set(winners.values()), {"a"})
        self.assertEqual(effective["cost"], 4/5)
        self.assertEqual(effective["walk"], 1/5)
        self.assertEqual(rows[0]["score"], rows[1]["score"])

    def test_ties_partial_data_and_extremes(self):
        # Exercise normalization of explicit weights, independent of Balanced's walk penalty.
        w = ranking.weights("balanced")
        for options in ([], [choice("one", 0, 2)], [choice("one", None, 1)]):
            ranking.rank(options, w)
        options = [choice(k, 5, 1) for k in ("b","a")] + [choice("z", 999999, 2)]
        rows, effective, winners = ranking.rank(options, w, profile="custom")
        self.assertEqual(set(winners.values()), {"a"})
        self.assertEqual(effective["cost"], 35/60)
        self.assertEqual(effective["walk"], 25/60)
        self.assertEqual(rows[0]["score"], rows[1]["score"])
        self.assertEqual(ranking.bands(rows)[5], "low")
        self.assertEqual(ranking.bands(rows[:2])[5], "mid")
        self.assertEqual(ranking.bands([choice("x",0,0)])[0], "free")
        a, b = choice("a",5,2), choice("b",5,2,availability=.7,drive=12)
        rows, effective, _ = ranking.rank([a,b], w, profile="custom")
        self.assertGreater(b["score"], a["score"])
        self.assertAlmostEqual(sum(effective.values()),1)
        self.assertEqual(ranking.normalize([a], dict.fromkeys(w,0))["cost"],35/60)

    def test_requested_example_then_restriction(self):
        near, cheap = choice("near",19,1), choice("cheap",5,2)
        rule = dict(restriction="NO STOPPING", days="daily", start_local="15:00", end_local="17:00")
        for hour in (13,14):
            stay = Stay(datetime(2026,12,28,hour,30),60)
            items = [near] if interval_conflicts([rule],stay) else [near,cheap]
            rows, _, awards = ranking.rank(items,ranking.weights("balanced"))
            self.assertEqual(awards["Closest"],"near")
            if hour == 13:
                self.assertEqual(awards["Cheapest"],"cheap")
                self.assertEqual(awards["Best Value"],"cheap")
                self.assertEqual(rows[0]["comparison"]["difference_cad"],14)
                self.assertEqual(rows[0]["comparison"]["extra_minutes"],1)
            else:
                self.assertNotIn("cheap",awards.values())
                self.assertNotIn("explanation",rows[0]["comparison"])

    def test_profiles_and_invalid_weights(self):
        a, b = choice("a",5,5), choice("b",10,1)
        self.assertEqual(ranking.rank([a,b], ranking.weights("money"))[0][0]["id"],"a")
        self.assertEqual(ranking.rank([a,b], ranking.weights("walking"))[0][0]["id"],"b")
        with self.assertRaises(SearchError):
            ranking.weights("custom", {"cost":1})

    def test_exclusive_and_inclusive(self):
        attr = {"clearance_m":2, "parking_type":"parkade"}
        fits = planner.qualifies
        self.assertTrue(fits(dict(budget=10,height_m=2,type="lot",walk_metres=400),attr,400,10))
        self.assertFalse(fits(dict(budget=10,under=True),attr,400,10))
        self.assertFalse(fits(dict(budget=10),attr,400,9,True))
        self.assertFalse(fits(dict(budget=0),attr,400,None))
        self.assertFalse(fits(dict(height_m=2),{"clearance_m":None},400,0))
        self.assertFalse(fits(dict(walk_minutes=5),attr,400.01,0))
        self.assertFalse(fits(dict(walk_minutes=5),attr,None,0))


class Planner(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.e = Engine()

    def search(self, **options):
        return self.e.search(dict(address="Rogers Arena",view="planner",arrival="2026-12-28T10:00")|options)

    def test_paging_and_focused_result(self):
        first = self.search(limit=1)
        self.assertGreater(first["total"],5)
        self.assertEqual(first["weights"]["drive"],0)
        self.assertIsNone(first["availability"]["probability"])
        page = self.search(limit=1,offset=1)
        self.assertNotEqual(page["options"],first["options"])
        self.assertEqual(page["recommendations"],first["recommendations"])
        k = first["recommendations"]["Closest"]["id"]
        focus = self.search(focus=k,limit=1)
        self.assertEqual(focus["options"][0]["id"],k)
        self.assertTrue(focus["options"][0]["walk"]["path"])
        self.assertEqual(first["options"][0]["comparison"]["difference_cad"],3)
        self.assertTrue(first["options"][0]["alternatives"])
        self.assertTrue(all(p[2]>=0 for p in first["heat"]))
        self.assertEqual(self.search(radius_km=.01)["total"],0)

    def test_combined_filters(self):
        f = dict(walk_minutes=10, budget=10,type="street")
        r = self.search(filters=f,sort="cheapest")
        self.assertTrue(r["options"])
        for o in r["options"]:
            self.assertEqual(o["parking_type"],"street")
            self.assertLessEqual(o["estimated_total_cad"],10)
            self.assertLessEqual(o["walk"]["minutes"],10)
        self.assertEqual(self.search(filters=dict(budget=0))["total"],0)
        free=self.search(filters=dict(budget=0),arrival="2026-12-28T22:00")
        self.assertGreater(free["total"],2)
        self.assertTrue(all(o["status"]=="waived" for o in free["options"]))
        cars=self.search(filters=dict(height_m=1.8,open_24h=True),radius_km=5)
        self.assertTrue(cars["options"])
        self.assertTrue(all(o["clearance_m"]>=1.8 and o["open_24h"] for o in cars["options"]))

    def test_private_site_and_access_are_separate(self):
        page=self.search(filters={"type":"private"},radius_km=5,limit=20)
        self.assertTrue(page["options"])
        for option in page["options"]:
            self.assertTrue(option["private_site"])
            site=self.e.locations[option["location_id"]]
            self.assertEqual(site["access"],"public")
            self.assertIn(site["ownership_evidence"],("private parkade","private complex"))
        self.assertFalse(self.e.features["precise-commerce-place"]["private_site"])
        self.assertFalse(self.e.features["i1790"]["open_24h"])
        self.assertTrue(self.e.features["i1779"]["open_24h"])
        self.assertIsNone(self.e.features["i1777"]["clearance_m"])

    def test_bad_inputs(self):
        for f in ({"budget":1.001},{"budget":True},{"budget":-1},{"height_m":0},{"walk_minutes":-1},
                  {"type":"ev"},{"open_24h":1},{"walk_metres":1.1},{"accessible":True}):
            with self.subTest(f=f),self.assertRaises(SearchError):
                self.search(filters=f)
        for q in (dict(offset=-1), dict(driver={"lat":49}),dict(profile="other"),dict(focus=[])):
            with self.assertRaises(SearchError):
                self.search(**q)

    def test_driver_and_ranking_scope(self):
        r=self.search(driver={"latitude":49.281063,"longitude":-123.1242888},profile="driving")
        self.assertGreater(r["weights"]["drive"],0)
        self.assertTrue(r["options"][0]["driver_path"])
        self.assertNotEqual(r["options"][0]["driver_path"],r["options"][0]["road_path"])
        self.assertEqual(self.search(profile="driving")["weights"]["drive"],0)

    def test_calendar_reprice_and_closure(self):
        example=dict(venue="Rogers Arena",name="Test only",start="2026-12-28T11:59",
                     end="2026-12-28T16:00", source="https://example.org",
                     updated="2026-12-26T11:00",closed_ids=["i1888"])
        with TemporaryDirectory() as d:
            p=Path(d)/"events.json"
            p.write_text(json.dumps([example]))
            self.e.calendar=events.load(p,self.e)
            try:
                r=self.search()
                self.assertTrue(r["events"])
                self.assertNotIn("i1888", [o["id"] for o in r["options"]])
                early=self.search(arrival="2026-12-28T09:59")
                site=next(o for o in early["options"] if o["id"]=="i1888")
                self.assertIsNone(next(t["total"] for t in site["alternatives"] if t["offset"]==15))
            finally:
                self.e.calendar=()
            p.write_text(json.dumps([example|{"source":"invalid"}]))
            with self.assertRaises(ValueError):
                events.load(p,self.e)
