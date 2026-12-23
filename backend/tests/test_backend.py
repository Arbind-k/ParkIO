"""Local regression and HTTP tests against the December 2026 ParkIO export."""

import json
import threading
import unittest
from datetime import datetime
from decimal import ROUND_HALF_UP, Decimal
from http.client import HTTPConnection

from backend.clock import Stay
from backend.geo import RoadNetwork, SearchError, Snap, metres, street
from backend.pricing import benefit, facility_estimate, meter_estimate
from backend.search import BASE, DEFAULTS, Engine, parse_stay, read_csv
from backend.server import make_server


def setUpModule():
    global engine
    engine = Engine()


def stay(at, minutes=120, event="unknown"):
    return Stay(datetime.fromisoformat(at), minutes, event)


def find(place="Rogers Arena", at="2026-12-22T10:00", **overrides):
    q = {"address": place} if isinstance(place, str) else place
    return engine.search({"arrival": at, **q, **overrides})


def price(key, s, station=None):
    return facility_estimate(
        engine.locations[key],
        engine.rates[key],
        engine.hours[key],
        s,
        station,
        engine.board,
    )


class AuditTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rows = read_csv(
            BASE / "04_Validation/pricing_test_results.csv",
            "location_id scenario test_type expected_cad",
        )

    def test_reference_meter_arithmetic(self):
        # The guide tests arithmetic alone, including deliberately overlong stays.
        # The actual API always enforces limits.
        dates = {
            "Mon-Thu": 21,
            "Friday": 18,
            "Saturday": 19,
            "Sunday": 20,
            "Holiday": 25,
        }
        screened = {k for k, _, _ in engine.options if k in engine.meters}
        self.assertEqual(len(screened), 535)
        self.assertEqual(screened, engine.free_meters)
        count = 0
        for t in self.rows:
            k = t["location_id"]
            if k not in screened or t["test_type"] != "guide_billing_function":
                continue
            day = dates[t["day_group"]]
            s = stay(f"2026-12-{day}T{t['start_local']}", int(t["minutes"]))
            actual = meter_estimate(engine.rates[k], s, enforce=False)
            expected = Decimal(t["expected_cad"]).quantize(
                Decimal("0.01"), rounding=ROUND_HALF_UP
            )
            self.assertIsNotNone(actual, t)
            self.assertEqual(Decimal(str(actual["estimated_total_cad"])), expected, t)
            count += 1
        self.assertEqual(count, 10700)

    def test_reference_facility_cases(self):
        dates = {
            "Mon": "12-21",
            "Tue": "12-22",
            "Wed": "12-23",
            "Fri": "12-18",
            "Sat": "12-19",
            "Holiday": "12-25",
            "Dec 2026": "12-02",
            "Jul 2026": "07-08",
            "Event": "12-19",
        }
        day_machine = next(
            t for t in engine.stations if t["purchase_check"] == "day_candidate"
        )
        count = 0
        for row in self.rows:
            if row["test_type"] != "audit_scenario":
                continue
            count += 1
            k, d = row["location_id"], row["day_group"]
            at = "2026-" + dates[d] + "T" + row["start_local"]
            s = stay(at, int(row["minutes"]), "event" if d == "Event" else "regular")
            with self.subTest(scenario=row["scenario"]):
                result = price(k, s, day_machine if k == "easy-62" else None)
                amount = result and result["estimated_total_cad"]
                if k == "easy-152" and d == "Event":
                    self.assertIsNone(result)
                    response = find(
                        "50 Pacific Boulevard",
                        at,
                        duration_minutes=s.duration,
                        event="event",
                    )
                    record = next(
                        t for t in response["event_rates"] if t["location_id"] == k
                    )
                    self.assertIsNone(record["estimated_total_cad"])
                    field = (
                        "upper_amount_cad"
                        if "Upper" in row["scenario"]
                        else "amount_cad"
                    )
                    amount = record["event_rates"][0][field]
                if k == "i1338":
                    result = find(
                        "88 West Pender Street", at, duration_minutes=s.duration
                    )
                    offer = next(
                        t
                        for t in result["conditional_free"]
                        if t["eligibility"] == "mall patrons"
                    )
                    self.assertIn("Register", offer["conditions"])
                    self.assertIsNone(offer["estimated_total_cad"])
                    amount = offer["if_qualified_cad"]
                expected = float(row["expected_cad"]) if row["expected_cad"] else None
                self.assertEqual(amount, expected)
        self.assertEqual(count, 16)


class PricingTests(unittest.TestCase):
    def test_rate_switches_and_stay_limits(self):
        rates = engine.rates["cov-630915"]

        def bill(at, n):
            return meter_estimate(rates, stay("2026-12-22T" + at, n))

        self.assertEqual(bill("17:30", 60)["estimated_total_cad"], 3.75)
        self.assertEqual(bill("21:30", 60)["estimated_total_cad"], 1.25)
        self.assertEqual(bill("08:30", 60)["estimated_total_cad"], 2.50)
        self.assertEqual(bill("22:00", 660)["estimated_total_cad"], 0)
        self.assertEqual(bill("22:00", 661)["estimated_total_cad"], 0.08)
        self.assertEqual(bill("23:30", 180)["price_basis"], "off_hours_only")
        self.assertIsNone(bill("09:00", 121))
        self.assertIsNone(bill("17:00", 121))
        self.assertIsNone(bill("12:00", 241))
        self.assertIsNone(
            meter_estimate(
                [r for r in rates if r["product"] == "hourly"], stay("2026-12-21T23:00")
            )
        )

    def test_timezones_and_invalid_dates(self):
        s = parse_stay(dict(DEFAULTS, arrival="2026-12-23T05:00:00Z"))
        self.assertEqual(s.arrival, datetime(2026, 12, 22, 22))
        for stamp in (
            "2026-11-31T10:00",
            "2026-03-08T02:10",
            "2027-12-31T23:00",
            "2025-12-31T11:00",
        ):
            with self.assertRaises(SearchError):
                parse_stay(dict(DEFAULTS, arrival=stamp))

    def test_later_starts_repeat_the_whole_stay(self):
        q = find({"lat": 49.281063, "lng": -123.1242888}, sort="nearest", limit=20)
        meter = next(t for t in q["paid"] if t["payment_zone"] == "60196")
        self.assertEqual(meter["estimated_total_cad"], 10.0)
        self.assertEqual(
            [
                (r["arrive_at"], r["estimated_total_cad"])
                for r in meter["cheaper_starts_today"]
            ],
            [("18:00", 5.0), ("22:00", 0.0)],
        )

    def test_early_bird_entry_and_exit(self):
        k = "precise-800-burrard-street"
        approved = price(k, stay("2026-12-21T08:00", 600))
        self.assertEqual(approved["estimated_total_cad"], 11)
        self.assertGreater(approved["savings_cad"], 0)
        self.assertNotEqual(
            price(k, stay("2026-12-21T09:00", 480))["discount"], "Early bird"
        )
        self.assertNotEqual(
            price(k, stay("2026-12-21T08:00", 601))["discount"], "Early bird"
        )
        self.assertIsNone(price(k, stay("2026-12-21T22:00", 120)))

    def test_unknown_evening_start(self):
        self.assertEqual(
            price("i2354", stay("2026-12-21T10:00"))["estimated_total_cad"], 3
        )
        self.assertIsNone(price("i2354", stay("2026-12-21T19:00")))

    def test_stanley_day_pass_and_restrictions(self):
        stations = [t for k, t, _ in engine.options if k == "easy-62"]
        self.assertTrue(
            all(
                t["regular_car_check"] != "bus_area"
                and t["purchase_check"] not in ("closure", "disputed")
                for t in stations
            )
        )
        candidate = next(t for t in stations if t["purchase_check"] == "day_candidate")
        other = next(t for t in stations if t["purchase_check"] != "day_candidate")
        self.assertEqual(
            price("easy-62", stay("2027-02-05T10:00", 240), candidate)[
                "estimated_total_cad"
            ],
            13.75,
        )
        self.assertIsNone(
            price("easy-62", stay("2026-12-21T12:00", 240), other)["discount"]
        )
        self.assertIsNone(price("easy-62", stay("2026-12-21T22:30", 60), candidate))

    def test_offer_expiration_and_duration(self):
        stamp = "2026-12-22T11:00"

        def qualifies(k, at, duration):
            o = next(r for r in engine.offers if r["location_id"] == k)
            return benefit(o, stay(at, duration), engine.hours[k])

        self.assertTrue(qualifies("easy-9", stamp, 120))
        self.assertFalse(qualifies("easy-9", "2026-12-28T11:00", 120))
        self.assertFalse(qualifies("easy-9", "2026-12-20T11:00", 120))
        self.assertFalse(qualifies("easy-9", stamp, 121))
        self.assertFalse(qualifies("i1338", stamp, 121))
        self.assertFalse(qualifies("i1338", "2026-12-21T09:00", 60))
        self.assertFalse(qualifies("hotel-van", "2027-05-01T10:00", 60))


class RouteTests(unittest.TestCase):
    @staticmethod
    def graph(turns=()):
        # A clockwise one-way block with a two-way exit on its east side.
        points = [
            [49.280, -123.120],
            [49.280, -123.119],
            [49.279, -123.119],
            [49.279, -123.120],
            [49.280, -123.118],
        ]
        edges = [
            [a, b, d, i, "", "residential"]
            for i, (a, b, d) in enumerate(
                ((0, 1, 1), (1, 2, 1), (2, 3, 1), (3, 0, 1), (1, 4, 3))
            )
        ]
        return RoadNetwork(dict(nodes=points, edges=edges, turns=turns))

    def test_one_way_detour_and_radius(self):
        g = self.graph()
        a = Snap(0, 0.2, (49.28, -123.1198), 0)
        b = Snap(0, 0.8, (49.28, -123.1192), 0)
        self.assertAlmostEqual(g.distances(a, 1000).route(b)[0], g.lengths[0] * 0.6)
        drive = g.distances(b, 1000)
        distance, state = drive.route(a)
        self.assertAlmostEqual(distance, g.lengths[0] * 0.4 + sum(g.lengths[1:4]))
        self.assertEqual(drive.path(a, state)[1:-1], g.points[1:4] + [g.points[0]])
        self.assertIsNone(g.distances(b, 100).route(a))
        self.assertEqual(drive.route(b)[0], 0)

    def test_turn_restriction(self):
        a = Snap(0, 0.2, (49.28, -123.1198), 0)
        b = Snap(4, 0.5, (49.28, -123.1185), 0)
        self.assertIsNotNone(self.graph().distances(a, 500).route(b))
        banned = self.graph([(1, 0, 4, "no_straight_on")])
        self.assertIsNone(banned.distances(a, 500).route(b))
        self.assertIsNone(
            self.graph([(1, 0, 1, "only_right_turn")]).distances(a, 500).route(b)
        )

    def test_geometry_matches_reported_kilometres(self):
        result = find("Rogers Arena", limit=12)
        long_route = False
        for row in result["paid"]:
            path = row["road_path"]
            length = sum(metres(p, q) for p, q in zip(path, path[1:]))
            self.assertAlmostEqual(length / 1000, row["driving_km"], delta=0.00052)
            self.assertTrue(row["address"].endswith("Vancouver, BC"))
            self.assertLessEqual(row["driving_km"], result["radius_km"])
            long_route |= length > metres(path[0], path[-1]) * 1.2
            for k in ("eta", "walking_km", "travel_minutes"):
                self.assertNotIn(k, row)
        self.assertTrue(long_route)


class SearchTests(unittest.TestCase):
    def test_landmarks_address_aliases_and_pin(self):
        for text in (
            "Canada Place",
            "999 Canada Place",
            "English Bay",
            "Stanley Park",
            "Burrard & Robson",
            "Vancouver Aquarium",
            "605 Expo Blvd, Vancouver, BC",
            "701 West Georgia St",
            "657 Hornby Street",
        ):
            with self.subTest(text=text):
                self.assertTrue(find(text)["paid"])
        manual = find({"lat": 49.281063, "lng": -123.1242888}, sort="nearest")
        self.assertTrue(manual["origin"]["nearby_address"])
        self.assertIn("Hornby", manual["paid"][0]["address"])
        self.assertEqual(
            engine.roads.edges[engine.snaps["precise-park-place"].edge][4],
            "Hornby Street",
        )
        self.assertEqual(
            engine.roads.edges[engine.snaps["i2354"].edge][4], "Prior Street"
        )

    def test_meter_civic_reference_stays_on_the_named_street(self):
        for k, label in engine.nearby.items():
            if k in engine.meters:
                self.assertEqual(
                    street(label), street(engine.locations[k]["address_label"])
                )

    def test_ranking_and_independent_groups(self):
        cheapest = find(limit=20)
        nearest = find(sort="nearest", limit=1)
        self.assertEqual(cheapest["best"], nearest["best"])
        self.assertEqual(
            nearest["paid"][0]["location_id"],
            nearest["best"]["nearest_paid"]["location_id"],
        )
        self.assertEqual(
            cheapest["paid"][0]["location_id"],
            cheapest["best"]["cheapest_paid"]["location_id"],
        )
        scores = [(p["estimated_total_cad"], p["driving_km"]) for p in cheapest["paid"]]
        self.assertEqual(scores, sorted(scores))
        self.assertTrue(all(p[0] > 0 for p in scores))
        self.assertFalse(cheapest["no_meter_fee"])
        self.assertTrue(cheapest["conditional_free"])
        self.assertTrue(cheapest["community_tips"])
        self.assertTrue(
            any(t["topic"].startswith("reddit") for t in cheapest["community_tips"])
        )
        for r in cheapest["conditional_free"] + cheapest["community_tips"]:
            self.assertIsNone(r["estimated_total_cad"])
            self.assertTrue(r["source_url"])
        self.assertFalse(find(include_tips=False)["community_tips"])
        self.assertFalse(
            {
                k
                for k, t, s in engine.options
                if engine.locations[k]["use_policy"]
                not in ("manual_comparison", "meter_estimate")
            }
        )
        self.assertFalse(any(not s for _, _, s in engine.options))

    def test_no_meter_fee_only_for_full_stay(self):
        late = find(at="2026-12-22T22:00")
        self.assertEqual(
            late["no_meter_fee"][0]["location_id"],
            late["best"]["nearest_no_meter_fee"]["location_id"],
        )
        self.assertTrue(
            all(
                t["estimated_total_cad"] == 0 and t["warnings"]
                for t in late["no_meter_fee"]
            )
        )
        self.assertFalse(find(at="2026-12-22T21:59")["no_meter_fee"])
        self.assertFalse(find(at="2026-12-22T08:30")["no_meter_fee"])

    def test_event_and_no_matches(self):
        for k in ("a9027", "i1940", "i1960", "i1338"):
            self.assertIsNone(price(k, stay("2026-12-21T14:00", 120, "event")))
        result = find(event="event", limit=20)
        self.assertNotIn("i1888", [r["location_id"] for r in result["paid"]])
        self.assertIn("i1888", [r["location_id"] for r in result["event_rates"]])
        self.assertIsNone(
            find("Vancouver Aquarium", radius_km=0.01)["best"]["cheapest_paid"]
        )

    def test_invalid_inputs_and_ambiguity(self):
        for q in (
            {},
            {"address": "xxxabcxyz"},
            {"address": "Science World"},
            {"address": False},
            {"lat": 1, "lon": 2},
            {"lat": True, "lng": -123.1},
            {"lat": 49.28, "lng": -123.1, "address": "Canada Place"},
            {"address": "Canada Place", "duration_minutes": 0},
            {"address": "Canada Place", "radius_km": float("nan")},
            {"address": "Canada Place", "limit": 100},
        ):
            with self.subTest(q=q), self.assertRaises(SearchError):
                engine.search(q)
        with self.assertRaises(SearchError) as raised:
            engine.search({"address": "Science World"})
        self.assertEqual(raised.exception.status, 409)
        self.assertGreater(len(raised.exception.choices), 1)


class WebTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = make_server(engine, port=0)
        cls.thread = threading.Thread(target=cls.app.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.app.shutdown()
        cls.app.server_close()
        cls.thread.join(timeout=2)

    def call(self, status, path, body=None, content_type="application/json"):
        c = HTTPConnection("127.0.0.1", self.app.server_port, timeout=8)
        try:
            c.request(
                "GET" if body is None else "POST",
                path,
                body=body,
                headers={"Content-Type": content_type},
            )
            r = c.getresponse()
            text = r.read()
            self.assertEqual(r.status, status, text[:300])
            return (
                json.loads(text)
                if "application/json" in r.getheader("Content-Type")
                else text.decode()
            )
        finally:
            c.close()

    def test_api_and_page(self):
        self.assertIn("ParkIO", self.call(200, "/"))
        self.assertIn("paths", self.call(200, "/api/map"))
        self.assertEqual(self.call(200, "/api/health")["screened_meters"], 535)
        self.assertTrue(self.call(200, "/api/suggest?q=605%20Expo")["suggestions"])
        r = self.call(
            200,
            "/api/search",
            '{"address":"Rogers Arena","arrival":"2026-12-22T10:00"}',
        )
        self.assertEqual(r["paid"][0]["address"], "605 Expo Boulevard, Vancouver, BC")
        self.assertEqual(r["paid"][0]["estimated_total_cad"], 2)
        self.assertFalse(r["live_availability"])

    def test_api_errors(self):
        for status, body in [
            (400, "[]"),
            (400, "{"),
            (400, '{"address":"Rogers Arena","duration_minutes":true}'),
            (404, '{"address":"xxxabcxyz"}'),
            (413, "z" * 16385),
            (422, '{"lat":48,"lng":-123}'),
        ]:
            self.assertIn("error", self.call(status, "/api/search", body))
        self.call(415, "/api/search", "{}", "text/plain")
        self.call(404, "/../README.md")
        self.call(405, "/api/search")


if __name__ == "__main__":
    unittest.main()
