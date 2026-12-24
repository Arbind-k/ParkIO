"""Independent examples for defects and boundary cases. No Internet or audit extras."""

from __future__ import annotations

import json
import random
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime
from http.client import HTTPConnection

from backend.clock import Stay, holidays, hours_ok, local
from backend.geo import RoadNetwork, SearchError, Snap, inside, metres
from backend.pricing import facility_estimate, meter_estimate, segment
from backend.search import DEFAULTS, Engine, coordinates, parse_stay, unique_by
from backend.server import make_server


def setUpModule():
    global eng
    eng = Engine()


def when(t="10:00", n=60, day="2026-12-22"):
    return Stay(datetime.fromisoformat(day + "T" + t), n, "regular")


def quote(key, s, rows=None):
    r = facility_estimate(
        eng.locations[key],
        eng.rates[key] if rows is None else rows,
        eng.hours[key],
        s,
        board=eng.board,
    )
    return r and r["estimated_total_cad"]


def search(**kw):
    return eng.search(
        dict({"address": "Rogers Arena", "arrival": "2026-12-22T10:00"}, **kw)
    )


class GeographicTests(unittest.TestCase):
    def test_independent_ellipsoid(self):
        # PROJ Geod.inv, WGS84
        self.assertAlmostEqual(
            metres((49.28, -123.12), (49.28, -123.1)), 1455.21498038143, delta=0.001
        )
        self.assertAlmostEqual(
            metres((49.277919, -123.109019), (49.2878273, -123.1124309)),
            1129.56809466454,
            delta=0.001,
        )

    def test_symmetric_nonnegative(self):
        rng = random.Random(49)
        for _ in range(200):
            a, b = [
                (rng.uniform(49.26, 49.32), rng.uniform(-123.16, -123.1))
                for _ in range(2)
            ]
            self.assertEqual(metres(a, a), 0)
            self.assertEqual(metres(a, b), metres(b, a))
            self.assertGreater(metres(a, b), 0)

    def test_boundary_has_one_policy(self):
        square = [[(0, 0), (0, 1), (1, 1), (1, 0), (0, 0)]]
        for p in [(0, 0), (0.5, 0), (1, 0.5), (0.5, 1), (1, 1), (0, 0.5)]:
            self.assertFalse(inside(*p, square))
        self.assertTrue(inside(0.5, 0.5, square))

    def test_latitude_bands_match_exhaustive_membership(self):
        rings = eng.places.coverage
        rng = random.Random(1234)
        points = [
            (rng.uniform(49.26, 49.32), rng.uniform(-123.17, -123.09))
            for _ in range(250)
        ]
        points.extend((y, x) for x, y in rings[0][::19])
        for y, x in points:
            self.assertEqual(eng.places.boundary.contains(y, x), inside(y, x, rings))

    def test_approach_ban_on_divided_road(self):
        g = eng.roads
        self.assertFalse(g.turn_ok(3306, 7695, 7877, 7847, 7696))

    def test_no_u_turn_does_not_ban_continuation(self):
        g = RoadNetwork(
            dict(
                nodes=[(49.28, x) for x in (-123.13, -123.12, -123.11)],
                edges=[[0, 1, 3, 9, "", "road"], [1, 2, 3, 9, "", "road"]],
                turns=[(1, 9, 9, "no_u_turn")],
            )
        )
        self.assertTrue(g.turn_ok(1, 0, 0, 1, 2))
        self.assertFalse(g.turn_ok(1, 0, 0, 0, 0))

    def test_only_reversal(self):
        g = RoadNetwork(
            dict(
                nodes=[(49.28, x) for x in (-123.13, -123.12, -123.11)],
                edges=[[0, 1, 3, 9, "", "road"], [1, 2, 3, 9, "", "road"]],
                turns=[(1, 9, 9, "only_u_turn")],
            )
        )
        self.assertFalse(g.turn_ok(1, 0, 0, 1, 2))
        self.assertTrue(g.turn_ok(1, 0, 0, 0, 0))

    def test_later_incoming_arc_can_unlock_exit(self):
        # 0 -> 1 -> 3 is banned, the longer 0 -> 2 -> 1 approach is legal.
        g = RoadNetwork(
            dict(
                nodes=[
                    (49.28, -123.12),
                    (49.28, -123.119),
                    (49.281, -123.12),
                    (49.28, -123.118),
                    (49.29, -123.13),
                    (49.29, -123.14),
                ],
                edges=[
                    [a, b, 1, i, "", "residential"]
                    for i, (a, b) in enumerate([(0, 1), (0, 2), (2, 1), (1, 3), (4, 5)])
                ],
                turns=[(1, 0, 3, "no_left_turn")],
            )
        )
        start = Snap(0, 0, g.points[0], 0)
        end = Snap(3, 1, g.points[3], 0)
        expected = sum(g.lengths[1:4])
        tree = g.distances(start, expected)
        self.assertAlmostEqual(tree.route(end)[0], expected)
        self.assertIsNone(g.distances(start, expected - 0.00001).route(end))
        self.assertIsNone(tree.route(Snap(4, 1, g.points[5], 0)))
        self.assertEqual(tree.route(Snap(1, 0, g.points[0], 0))[0], 0)

    def test_opposing_direction_and_dead_end(self):
        g = RoadNetwork(
            dict(
                nodes=[(49.28, -123.12), (49.28, -123.119)],
                edges=[[0, 1, 2, 1, "", "road"]],
                turns=[],
            )
        )
        a = Snap(0, 0, g.points[0], 0)
        b = Snap(0, 1, g.points[1], 0)
        self.assertIsNone(g.distances(a, 500).route(b))
        self.assertAlmostEqual(g.distances(b, 500).route(a)[0], g.lengths[0])

    def test_snap_limit_and_tie(self):
        g = RoadNetwork(
            dict(
                nodes=[(49.28, -123.12), (49.28, -123.119)],
                edges=[[0, 1, 3, 8, "A", "road"], [0, 1, 3, 9, "B", "road"]],
                turns=[],
            )
        )
        self.assertEqual(g.snap(49.28, -123.1191).edge, 0)
        self.assertEqual(g.snap(49.28, -123.1191, "B").edge, 1)
        self.assertIsNone(g.snap(49.281, -123.1195, max_gap=100))

    def test_too_distant_road(self):
        with self.assertRaises(SearchError) as ctx:
            eng.origin({"lat": 49.272, "lon": -123.118})
        self.assertEqual(ctx.exception.status, 422)
        self.assertNotIn("easy-54", {i for i, t, s in eng.options})

    def test_gaps_shown_not_added(self):
        r = search(limit=1)
        a, b = r["origin"], r["paid"][0]
        self.assertAlmostEqual(a["snap_distance_m"], 55.768, delta=0.1)
        self.assertEqual(b["road_path"][0], a["road_point"])
        self.assertEqual(b["road_path"][-1], b["access_point"])
        self.assertAlmostEqual(
            b["destination_snap_m"],
            metres(coordinates(b), b["access_point"]),
            delta=0.01,
        )
        self.assertAlmostEqual(
            b["straight_line_m"], metres(coordinates(a), coordinates(b)), delta=0.01
        )
        self.assertIn("destination_snap_m", r["best"]["cheapest_paid"])
        self.assertAlmostEqual(b["drive_m"], b["driving_km"] * 1000, delta=0.501)


class TariffTests(unittest.TestCase):
    def test_daily_ceiling_and_reset(self):
        self.assertEqual(quote("easy-90", when("10:00", 300)), 35.50)
        self.assertEqual(quote("easy-90", when("21:00", 780)), 24.50)
        self.assertEqual(quote("easy-90", when("21:00", 540)), 17.25)
        self.assertEqual(quote("easy-90", when("09:00", 1440)), 35.50)

    def test_expiring_inactive_cap_cannot_restart_charge(self):
        self.assertEqual(quote("i1646", when("18:00", 120)), 5.5)

    def test_duration_pass_needs_all_dates(self):
        rows = [
            dict(x, expiration_date="2026-12-22")
            if x["product"] == "duration" and x["minutes"] == "1440"
            else x
            for x in eng.rates["a9027"]
        ]
        self.assertNotEqual(quote("a9027", when("10:00", 900), rows), 21)

    def test_conflicting_caps_and_primary(self):
        def row(product, v, minutes=""):
            return dict(
                product=product,
                minutes=minutes,
                amount_cad=v,
                days="daily",
                start_local="09:00",
                end_local="17:00",
            )

        rate = row("hourly", "5", "60")
        cases = [
            (row("day_cap", "7"), row("day_cap", "8")),
            (row("flat", "4"), row("flat", "8")),
            (row("per_interval", "1", "10"), row("per_interval", "3", "10")),
            (row("duration", "1", "180"), row("duration", "2", "180")),
        ]
        for a, b in cases:
            with self.subTest(a=a):
                self.assertIsNone(segment([rate, a, b], 180))
        self.assertIsNone(segment([row("day_cap", "7")], 120))

    def test_restricted_and_incomplete(self):
        self.assertIsNone(quote("easy-35", when()))
        self.assertIsNone(quote("i1888", when(), []))
        self.assertIsNone(quote("easy-63-3", when(day="2027-05-06")))
        self.assertIsNone(quote("precise-dennys-on-davie", when(n=241)))
        self.assertEqual(quote("precise-dennys-on-davie", when(n=240)), 13)
        self.assertEqual(quote("precise-1221-thurlow-street", when(n=61)), 5)

    def test_rate_override(self):
        self.assertEqual(quote("easy-65", when(n=300, day="2027-01-02")), 20)
        self.assertEqual(quote("easy-65", when("18:00", 30, day="2027-01-02")), 11)
        self.assertEqual(quote("easy-65", when("17:00", 120, day="2027-01-01")), 15.75)
        self.assertIsNone(quote("easy-65", when("21:30", 31, day="2027-01-04")))

    def test_no_fee_requires_explicit_coverage(self):
        k = "cov-630915"
        rates = eng.rates[k]
        for bad in (
            [],
            rates + rates,
            [dict(x, amount_cad="") for x in rates],
            [dict(x, expiration_date="2026-12-21") for x in rates],
        ):
            self.assertIsNone(meter_estimate(bad, when("23:15")))
        self.assertIsNone(
            meter_estimate(
                [dict(x, effective_date="2026-12-23") for x in rates], when()
            )
        )

    def test_clock_and_holidays(self):
        self.assertIn(date(2026, 4, 3), holidays(2026))
        self.assertIn(date(2027, 3, 26), holidays(2027))
        for iso, value in [
            ("2026-03-08T09:59+00:00", "2026-03-08T01:59"),
            ("2026-03-08T10:00+00:00", "2026-03-08T03:00"),
            ("2026-11-01T09:30+00:00", "2026-11-01T02:30"),
            ("2027-01-01T06:59+00:00", "2026-12-31T23:59"),
            ("2024-11-03T08:30+00:00", "2024-11-03T01:30"),
            ("2024-11-03T09:30+00:00", "2024-11-03T01:30"),
        ]:
            self.assertEqual(
                local(datetime.fromisoformat(iso)), datetime.fromisoformat(value)
            )
        for t in (
            "2026-03-08T01:30",
            "2027-02-29T00:00",
            "2028-02-29T01:00",
            "2026-10-30T06:30+01:60",
            "2026-12-20T11:00:59",
        ):
            with self.subTest(t=t), self.assertRaises(SearchError):
                parse_stay(dict(DEFAULTS, arrival=t))
        self.assertEqual(
            search(arrival="2026-12-31T23:30", duration_minutes=60)["departure"],
            "2027-01-01T00:30",
        )
        self.assertEqual(
            search(arrival="2027-12-31T23:59", duration_minutes=1)["departure"],
            "2028-01-01T00:00",
        )
        self.assertTrue(hours_ok("a169", {}, when("00:30", 30)))

    def test_gap_end(self):
        with self.assertRaises(SearchError):
            parse_stay(dict(DEFAULTS, arrival="2026-03-08T01:00", duration_minutes=60))


class SearchRegression(unittest.TestCase):
    def test_deterministic_and_uncapped(self):
        q = {"address": "Burrard & Robson", "arrival": "2026-12-22T10:00", "limit": 1}
        r = eng.search(q)
        self.assertEqual(eng.search(q), r)
        self.assertEqual(
            eng.search(dict(q, limit=20, sort="nearest"))["best"], r["best"]
        )
        one = eng.compare_all(dict(q, radius_km=0.5))
        two = eng.compare_all(dict(q, radius_km=1.5))
        for group in one["counts"]:

            def ids(v, group=group):
                return {
                    (
                        x.get("location_id"),
                        x.get("station_id"),
                        x.get("offer_id"),
                        x.get("lead_id"),
                    )
                    for x in v[group]
                }

            self.assertLessEqual(ids(one), ids(two))
            self.assertEqual(len(two[group]), two["counts"][group])
        self.assertEqual(two["best"], r["best"])

    def test_invalid_or_duplicate_data(self):
        for items in [[dict(id="1"), dict(id="1")], [dict(id="")]]:
            with self.assertRaises(ValueError):
                unique_by(items, "id")
        for a, b in [("nan", "-123.1"), ("-123", "49.2"), ("49.28", "Infinity")]:
            with self.assertRaises(ValueError):
                coordinates(dict(latitude=a, longitude=b))

    def test_inputs(self):
        for kw in [
            dict(duration_minutes=1441),
            dict(radius_km=0.0099),
            dict(include_tips=1),
            dict(holiday=0),
            dict(sort="price"),
            dict(event=1),
            dict(extra=0),
            dict(duration_minutes=1.01),
            dict(arrival=""),
            dict(radius_km=12.01),
        ]:
            with self.assertRaises(SearchError):
                search(**kw)
        self.assertEqual(eng.metadata()["location_count"], 1170)
        self.assertFalse(search(holiday=False, arrival="2026-12-25T10:00")["holiday"])

    def test_response_mutation(self):
        x = search()
        x["paid"][0]["warnings"].clear()
        y = search()
        self.assertTrue(y["paid"][0]["warnings"])
        self.assertEqual(y["paid"][0]["availability"], "unknown")


class HTTPRegression(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = make_server(eng, port=0)
        cls.t = threading.Thread(target=cls.app.serve_forever, daemon=True)
        cls.t.start()

    @classmethod
    def tearDownClass(cls):
        cls.app.shutdown()
        cls.t.join(3)
        cls.app.server_close()

    def call(self, verb, path, body=None):
        c = HTTPConnection("127.0.0.1", self.app.server_port, timeout=20)
        try:
            c.request(verb, path, body, {"Content-Type": "application/json"})
            r = c.getresponse()
            result = json.loads(r.read())
            return r.status, r.getheader("Allow"), result
        finally:
            c.close()

    def test_invalid_json_fields(self):
        for body in [
            '{"address":"Rogers Arena","limit":1,"limit":2}',
            '{"address":"Rogers Arena","radius_km":NaN}',
            r'{"\ud800":1}',
            r'{"address":"\udcff"}',
            "",
            b"\xff",
        ]:
            with self.subTest(body=body):
                s, _, obj = self.call("POST", "/api/search", body)
                self.assertEqual(s, 400)
                self.assertEqual(obj["suggestions"], [])
        self.assertEqual(self.call("GET", "/api/health")[0], 200)

    def test_methods(self):
        for verb, path, allowed in [
            ("GET", "/api/search", "POST"),
            ("POST", "/api/map", "GET"),
            ("PUT", "/api/health", "GET"),
            ("DELETE", "/api/search", "POST"),
        ]:
            with self.subTest(verb=verb):
                self.assertEqual(self.call(verb, path)[:2], (405, allowed))
        self.assertEqual(self.call("GET", "/api/suggest?q=" + "x" * 181)[0], 400)

    def test_parallel_requests(self):
        self.assertGreaterEqual(self.app.request_queue_size, 50)

        def fetch(i):
            at = "10:00" if i % 2 else "22:00"
            body = json.dumps(
                dict(
                    address="Rogers Arena",
                    arrival="2026-12-22T" + at,
                    radius_km=0.5,
                    limit=1,
                )
            )
            s, _, result = self.call("POST", "/api/search", body)
            self.assertEqual(s, 200)
            self.assertTrue(result["arrival"].endswith(at))
            self.assertEqual(result["live_availability"], False)

        with ThreadPoolExecutor(10) as pool:
            list(pool.map(fetch, range(20)))


class ExportTests(unittest.TestCase):
    def test_addresses_with_far_apart_city_points(self):
        with self.assertRaises(SearchError) as info:
            eng.origin({"address": "2000 W Georgia St"})
        self.assertEqual(info.exception.status, 409)
        self.assertGreaterEqual(len(info.exception.choices), 2)
        self.assertGreater(
            search(address="Canada Place")["origin"]["address_spread_m"], 100
        )

    def test_conflicting_meter_street_quarantined(self):
        self.assertIn("cov-621112", eng.unmatched_meters)
        result = eng.compare_all(
            {
                "address": "Burrard & Robson",
                "radius_km": 2,
                "arrival": "2026-12-22T10:00",
            }
        )
        self.assertFalse(
            eng.unmatched_meters.intersection(r["location_id"] for r in result["paid"])
        )
        self.assertFalse(any(r["location_id"] == "easy-54" for r in result["paid"]))

    def test_all_calendar_dates(self):
        # Vancouver civil calendar, statutory dates only. No substitute holidays.
        for y, expected in [
            (2026, "0101 0216 0403 0518 0701 0803 0907 0930 1012 1111 1225"),
            (2027, "0101 0215 0326 0524 0701 0802 0906 0930 1011 1111 1225"),
        ]:
            self.assertEqual(
                sorted(d.strftime("%m%d") for d in holidays(y)), expected.split()
            )
        self.assertTrue(when("23:00", 120, "2026-12-31").holiday(1))
        self.assertTrue(
            when("23:00", 120, "2024-02-28").date_at(1) == date(2024, 2, 29)
        )

    def test_bad_records_fail_at_load(self):
        from backend.integrity import validate_rows

        for fields in [
            {"currency": "USD"},
            {"amount_cad": "NaN"},
            {"amount_cad": "-1.00"},
            {"amount_cad": "1.00", "upper_amount_cad": "0.50"},
            {"end_local": "22:60"},
            {"minutes": "0"},
            {"limit_minutes": "-1"},
            {"effective_date": "2027-02-29"},
            {"expiration_date": "2026-04-20", "effective_date": "2026-04-21"},
            {"location_id": "bad"},
            {"longitude": "0", "latitude": "0"},
            {"abc": None},
            {"amount_cad": "", "use_policy": "manual_comparison"},
        ]:
            with self.subTest(fields=fields), self.assertRaises(ValueError):
                validate_rows("parking_rates", [fields], eng.locations)

    def test_relations_and_counts(self):
        from backend.integrity import reconcile
        from backend.search import BASE, read_csv

        rates = [row for batch in eng.rates.values() for row in batch]
        data = BASE / "01_Cleaned_Data"
        free = read_csv(data / "free_parking.csv", "offer_id")
        rules = read_csv(data / "parking_restrictions.csv", "location_id")
        for records, hours, meters, offers in [
            (rates, {}, eng.meters, eng.offers),
            (rates, eng.hours, {}, eng.offers),
            (rates[1:], eng.hours, eng.meters, eng.offers),
            (rates, eng.hours, eng.meters, [dict(eng.offers[0], amount_cad="99")]),
            (
                rates,
                eng.hours,
                dict(
                    eng.meters,
                    **{"cov-630915": dict(eng.meters["cov-630915"], latitude="49.299")},
                ),
                eng.offers,
            ),
        ]:
            with self.assertRaises(ValueError):
                reconcile(eng.locations, meters, hours, records, rules, free, offers)

    def test_no_request_reloads_and_cache_is_bounded(self):
        from pathlib import Path
        from unittest.mock import patch

        with patch.object(
            Path, "open", side_effect=AssertionError("query reloaded data")
        ):
            first = search(limit=1)
            old = eng._price.cache_info()
            first["paid"][0]["breakdown"][0]["amount_cad"] = 999
            second = search(limit=1)
            self.assertEqual(second["paid"][0]["breakdown"][0]["amount_cad"], 2)
            info = eng._price.cache_info()
            self.assertGreater(info.hits, old.hits)
            self.assertLessEqual(info.currsize, info.maxsize)
            self.assertLessEqual(info.maxsize, 4096)

    def test_no_price_after_expiry(self):
        # An overnight product cannot be used past its last valid date.
        rows = [dict(x, expiration_date="2026-12-22") for x in eng.rates["easy-152"]]
        self.assertIsNone(quote("easy-152", when("22:45", 80), rows))
        self.assertIsNotNone(quote("easy-152", when("22:45", 75), rows))

    def test_all_summaries_follow_eligibility(self):
        r = search(arrival="2026-12-22T22:00", limit=1)
        self.assertTrue(r["best"]["nearest_no_meter_fee"]["warnings"])
        for group in ("conditional_free", "community_tips", "event_rates"):
            self.assertTrue(all(row["estimated_total_cad"] is None for row in r[group]))
        self.assertFalse(r["live_availability"])
