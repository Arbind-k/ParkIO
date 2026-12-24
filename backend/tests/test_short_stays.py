"""Public quotes, withheld minimums, delayed starts and lot purchase units."""

import json
import threading
import unittest
from datetime import datetime
from http.client import HTTPConnection
from unittest.mock import patch

from backend.clock import Stay
from backend.pricing import facility_estimate
from backend.search import Engine
from backend.server import make_server

EXPO = dict(lat=49.2785261, lon=-123.1066242)
TAYLOR = dict(lat=49.2797802, lon=-123.1060926)


def setUpModule():
    global engine
    engine = Engine()


def query(t="21:58", n=120, date="2026-12-22", **opts):
    return dict(TAYLOR, arrival=date + "T" + t, duration_minutes=n, **opts)


def lot(key, time, duration, date="2026-12-22", event="regular"):
    station = next(
        (
            v
            for k, v, s in engine.options
            if k == key and v and v["purchase_check"] == "day_candidate"
        ),
        None,
    )
    return facility_estimate(
        engine.locations[key],
        engine.rates[key],
        engine.hours[key],
        Stay(datetime.fromisoformat(date + "T" + time), duration, event),
        station,
        engine.board,
    )


class ShortStays(unittest.TestCase):
    def test_last_two_minutes_no_five_cent_offer(self):
        r = engine.search(query())
        self.assertFalse(r["no_meter_fee"])
        self.assertIsNone(r["best"]["nearest_no_meter_fee"])
        self.assertGreater(r["counts"]["check_price"], 0)
        row = next(x for x in r["check_price"] if x["payment_zone"] == "67231")
        self.assertEqual(row["meter_payment"]["paid_minutes"], 2)
        self.assertIsNone(row["estimated_total_cad"])
        self.assertEqual(row["price_status"], "unknown")
        self.assertEqual(row["price_basis"], "meter_minimum_unconfirmed")
        self.assertEqual([x["amount_cad"] for x in row["breakdown"]], [None, 0])
        self.assertFalse(any(x["kind"] == "street_meter" for x in r["paid"]))
        self.assertNotIn('"estimated_total_cad": 0.05', json.dumps(r))
        self.assertTrue(row["road_path"])
        self.assertFalse(row["meter_payment"]["checkout_verified"])

    def test_full_duration_and_correct_locations(self):
        q = query(**EXPO, limit=8)
        r = engine.search(q)
        draft = r["free_later"]
        self.assertEqual(draft["wait_minutes"], 2)
        self.assertEqual(draft["arrival"], "2026-12-22T22:00")
        self.assertEqual(draft["departure"], "2026-12-23T00:00")
        self.assertEqual(r["departure"], "2026-12-22T23:58")
        later = engine.compare_all(dict(q, arrival=draft["arrival"]))
        self.assertEqual(later["counts"]["no_meter_fee"], draft["count"])
        self.assertTrue(draft["examples"])
        self.assertEqual(
            len(set(x["address"] for x in draft["examples"])), len(draft["examples"])
        )
        for item in draft["examples"]:
            self.assertIn(
                item["location_id"], {x["location_id"] for x in later["no_meter_fee"]}
            )
        self.assertIsNone(later["free_later"])
        self.assertFalse(later["check_price"])

    def test_delay_boundaries(self):
        for t, n, delay in [
            ("21:29", 120, None),
            ("21:30", 120, 30),
            ("21:59", 1, 1),
            ("21:59", 660, 1),
            ("21:59", 661, None),
            ("22:00", 1, None),
            ("08:59", 2, None),
            ("17:59", 20, None),
        ]:
            with self.subTest(t=t, n=n):
                a = engine.search(query(t, n))["free_later"]
                self.assertEqual(a and a["wait_minutes"], delay)

    def test_no_false_offer_for_invalid_shift(self):
        for date, n in [("2027-12-31", 121), ("2026-03-07", 240)]:
            r = engine.search(query("21:58", n, date))
            self.assertIsNone(r["free_later"])
            for row in r["paid"]:
                self.assertFalse(
                    any(s["arrive_at"] == "22:00" for s in row["cheaper_starts_today"])
                )

    def test_waiver_and_drive_required(self):
        with patch.object(engine, "free_meters", set()):
            self.assertIsNone(engine.search(query())["free_later"])
        r = engine.search(query(lat=49.277919, lon=-123.109019, radius_km=0.01))
        self.assertIsNone(r["free_later"])

    def test_same_path_for_capped_and_full(self):
        for t in ("21:30", "21:58", "22:00", "10:00"):
            q = query(t, limit=1)
            a, b = engine.search(q), engine.compare_all(q)
            self.assertEqual(a["best"], b["best"])
            self.assertEqual(a["free_later"], b["free_later"])
            for key in a["counts"]:
                self.assertEqual(a[key], b[key][:1])
                self.assertEqual(a["counts"][key], len(b[key]))

    def test_checkout_boundary_and_no_false_zero(self):
        for t, n, group, total in [
            ("21:20", 40, "paid", 1),
            ("21:21", 39, "check_price", None),
            ("09:00", 29, "check_price", None),
            ("09:00", 30, "paid", 1),
            ("22:00", 660, "no_meter_fee", 0),
            ("22:00", 661, "check_price", None),
        ]:
            with self.subTest(t=t, n=n):
                r = engine.search(query(t, n, sort="nearest", limit=20))
                row = next(x for x in r[group] if x["payment_zone"] == "67231")
                self.assertEqual(row["estimated_total_cad"], total)

    def test_no_mutable_cache_leak(self):
        a = engine.search(query())
        a["free_later"]["examples"].clear()
        a["check_price"][0]["meter_payment"]["paid_minutes"] = 123
        a["check_price"][0]["breakdown"][0]["amount_cad"] = 99
        b = engine.search(query())
        self.assertTrue(b["free_later"]["examples"])
        self.assertEqual(b["check_price"][0]["meter_payment"]["paid_minutes"], 2)
        self.assertIsNone(b["check_price"][0]["breakdown"][0]["amount_cad"])

    def test_multiple_paid_intervals(self):
        r = engine.search(query("21:58", 722, limit=20))
        self.assertIsNone(r["free_later"])
        p = next(x for x in r["check_price"] if x["payment_zone"] == "67231")
        self.assertEqual(p["meter_payment"]["paid_minutes"], 62)

    def test_zone_utc_and_event_restrictions(self):
        a = engine.search(dict(query(), arrival="2026-12-23T04:58Z", event="event"))
        self.assertEqual(a["free_later"]["wait_minutes"], 2)
        self.assertIn("event", a["free_later"]["warning"].lower())
        self.assertNotIn("i1888", [x["location_id"] for x in a["paid"]])

    def test_passes_round_up_to_whole_hours(self):
        for t, n, expected in [
            ("10:00", 1, 4.25),
            ("10:00", 30, 4.25),
            ("10:00", 60, 4.25),
            ("10:00", 61, 8.50),
            ("10:00", 121, 12.75),
            ("22:58", 2, 4.25),
        ]:
            self.assertEqual(lot("easy-62", t, n)["estimated_total_cad"], expected)
        self.assertIsNone(lot("easy-62", "22:58", 3))
        self.assertEqual(
            lot("easy-62", "10:00", 30, "2026-07-01")["estimated_total_cad"], 4.75
        )

    def test_operator_units_and_flat_rates(self):
        for key, t, n, expected in [
            ("precise-1221-thurlow-street", "10:00", 30, 3),
            ("precise-1221-thurlow-street", "10:00", 61, 5),
            ("precise-800-burrard-street", "10:00", 16, 4.50),
            ("i563", "10:00", 15, 0.70),
            ("i1888", "22:58", 2, 2),
            ("i1888", "10:00", 121, 4),
            ("i1646", "18:45", 30, 3.5),
            ("easy-90", "21:30", 30, 7.25),
            ("easy-90", "21:58", 2, 7.25),
            ("easy-90", "21:58", 3, 17.25),
            ("easy-90", "22:00", 1, 10),
        ]:
            with self.subTest(key=key, t=t, n=n):
                self.assertEqual(lot(key, t, n)["estimated_total_cad"], expected)
        self.assertIsNone(lot("i1888", "22:58", 3))

    def test_uninterrupted_products_across_maximum_change(self):
        cases = [
            ("precise-800-burrard-street", "14:58", 15, 2.25),
            ("precise-800-burrard-street", "14:58", 16, 4.50),
            ("precise-777-hornby-street", "17:58", 15, 4.50),
            ("precise-commerce-place", "08:58", 15, 9.50),
            ("precise-1501-haro-street", "17:58", 30, 3),
            ("i808", "17:58", 30, 7),
            ("i808", "17:58", 61, 10.50),
            ("a9051", "17:58", 30, 4.74),
            ("a9051", "17:58", 31, 9.14),
            ("precise-1221-thurlow-street", "23:58", 30, 3),
        ]
        for k, t, n, value in cases:
            with self.subTest(k=k, t=t, n=n):
                p = lot(k, t, n)
                self.assertEqual(p["estimated_total_cad"], value)
                self.assertEqual(len(p["breakdown"]), 1)
                self.assertEqual(p["breakdown"][0]["stay_minutes"], n)

    def test_separate_products_and_cheaper_caps_survive(self):
        self.assertEqual(lot("easy-152", "17:45", 30)["estimated_total_cad"], 5.20)
        self.assertEqual(
            lot("precise-800-burrard-street", "14:58", 100)["estimated_total_cad"],
            10.75,
        )
        self.assertEqual(
            lot("precise-800-burrard-street", "15:00", 100)["estimated_total_cad"], 8.50
        )
        self.assertEqual(lot("easy-90", "21:58", 120)["estimated_total_cad"], 17.25)

    def test_purchase_details(self):
        for k, minutes, billed in [
            ("easy-90", 30, 60),
            ("easy-62", 1, 60),
            ("i1888", 2, 120),
            ("precise-1221-thurlow-street", 61, 90),
            ("precise-800-burrard-street", 16, 30),
        ]:
            part = lot(k, "10:00", minutes)["breakdown"][0]
            self.assertEqual(part["billed_minutes"], billed)
            self.assertEqual(part["stay_minutes"], minutes)

    def test_http_result(self):
        with make_server(engine, port=0) as srv:
            thread = threading.Thread(target=srv.serve_forever, daemon=True)
            thread.start()
            try:
                conn = HTTPConnection("127.0.0.1", srv.server_port, timeout=8)
                conn.request(
                    "POST",
                    "/api/search",
                    json.dumps(query()),
                    {"Content-Type": "application/json"},
                )
                response = conn.getresponse()
                self.assertEqual(response.status, 200)
                r = json.loads(response.read())
                self.assertIsNone(r["check_price"][0]["estimated_total_cad"])
                self.assertTrue(r["free_later"]["examples"])
                self.assertTrue(all(x["kind"] != "street_meter" for x in r["paid"]))
                conn.close()
            finally:
                srv.shutdown()
                thread.join()


class ReviewedApproaches(unittest.TestCase):
    def test_richards_is_a_separate_approach_from_source(self):
        from backend.geo import metres
        from backend.integrity import coordinates

        raw = coordinates(engine.locations["i2377"])
        place, road = engine.origin({"address": "655 Richards Street"})
        self.assertGreater(metres(raw, coordinates(place)), 450)
        r = engine.compare_all(
            dict(
                address="655 Richards Street",
                arrival="2026-12-22T10:00",
                duration_minutes=30,
            )
        )
        spot = next(x for x in r["paid"] if x["location_id"] == "i2377")
        self.assertEqual(coordinates(spot), coordinates(place))
        self.assertEqual(spot["approach_street"], "Richards Street")
        self.assertEqual(spot["access_confidence"], "review")
        self.assertEqual(spot["drive_m"], 0)
        self.assertIn("conflicts", spot["access_note"])
        self.assertEqual(spot["access_point"], road.point)

    def test_two_post_tariffs_one_hamilton_approach(self):
        upper = "precise-the-post-l5-l6"
        lower = "precise-the-post-p1-p2"
        self.assertEqual(engine.snaps[upper], engine.snaps[lower])
        self.assertEqual(engine.roads.names[engine.snaps[upper].edge], "hamilton st")
        self.assertIn("upper ramp", engine.route_sites[upper]["access_note"])
        self.assertEqual(lot(upper, "21:30", 30)["estimated_total_cad"], 7)
        self.assertIsNone(lot(upper, "21:30", 31))

    def test_explicit_seymour_and_hornby_entrances(self):
        for k in ["i116", "a9149", "easy-18", "a9105"]:
            pt = engine.snaps[k]
            self.assertEqual(engine.roads.names[pt.edge], "seymour st")
            self.assertLessEqual(pt.gap, 80)
        self.assertEqual(engine.roads.names[engine.snaps["a9113"].edge], "hornby st")
        self.assertEqual(
            engine.roads.edges[engine.snaps["i1790"].edge][4], "Pantages Lane"
        )

    def test_frontage_does_not_open_highways_or_unnamed_pins(self):
        from backend.geo import RoadNetwork

        g = RoadNetwork(
            dict(
                nodes=[(49.28, -123.12), (49.28, -123.119), (49.28, -123.118)],
                edges=[
                    [0, 1, 1, 101, "Seymour Street", "trunk"],
                    [1, 2, 1, 105, "Other Street", "trunk"],
                ],
                turns=[],
            )
        )
        self.assertIsNone(g.snap(49.28, -123.1195))
        self.assertIsNone(g.snap(49.28, -123.1185, "Other Street"))
        self.assertEqual(g.snap(49.28, -123.1195, "Seymour St").edge, 0)
        self.assertIsNone(
            g.snap(49.281, -123.1195, "Seymour St", 80, require_street=True)
        )

    def test_conflicting_lot_not_ranked_or_called_free(self):
        r = engine.compare_all(
            dict(
                address="657 Hornby Street",
                arrival="2026-12-22T10:00",
                duration_minutes=60,
                radius_km=0.2,
            )
        )
        spot = next(x for x in r["check_price"] if x["location_id"] == "a9113")
        self.assertIsNone(spot["estimated_total_cad"])
        self.assertEqual(spot["approach_street"], "Hornby Street")
        self.assertEqual(spot["price_basis"], "conflicting_rates")
        self.assertTrue(spot["road_path"])
        self.assertNotIn(
            "a9113", [x["location_id"] for x in r["paid"] + r["no_meter_fee"]]
        )
        self.assertIsNone(lot("a9113", "18:31", 30))
        self.assertIsNone(lot("a9113", "11:00", 30, "2026-12-19"))
