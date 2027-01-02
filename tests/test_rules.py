"""Small tariff, civil-time, geography and ranking fixtures independent of the CSV snapshot."""

from datetime import datetime, timedelta
from types import SimpleNamespace
import unittest

from backend import planner, pricing, ranking
from backend.clock import Stay, hours_ok, matches
from backend.filters import qualifies
from backend.geo import RoadNetwork, SearchError, project
from backend.request import parse_stay
from backend.shortlist import spot

SITE = dict(location_id="test", use_policy="manual_comparison", access="public",
            conditions="", hours_or_gate="24 hours")
HOURS = dict(hours_basis="listed_access", window_type="all_day")
ATTRS = dict(parking_type="parkade", private_site=True, clearance_m=1.9,
             open_24h=False, credit_card=False)


def stay(at="10:00", minutes=60, day="2027-01-15"):
    return Stay(datetime.fromisoformat(day + "T" + at), minutes)


def rate(product="hourly", amount="3.00", **changes):
    return {
        "location_id": "test", "product": product, "amount_cad": amount, "upper_amount_cad": "",
        "rate_id": product, "use_policy": "manual_comparison", "eligibility": "public",
        "verification_status": "Verified", "tax": "included", "days": "daily",
        "start_local": "", "end_local": "", "window_type": "all_day", "terms": "",
        "minutes": "60", "limit_minutes": "", "source_url": "https://example.org/rates",
        **changes,
    }


def meter_bands():
    common = dict(use_policy="meter_estimate", unit_limit_status="no_limit_in_export")
    return [
        rate(amount="3.00", start_local="09:00", end_local="18:00", rate_id="day", **common),
        rate(amount="6.00", start_local="18:00", end_local="22:00", rate_id="night", **common),
        rate("meter_off_hours", "0.00", eligibility="public_if_legal", use_policy="conditions_only",
             start_local="22:00", end_local="09:00", rate_id="waiver"),
    ]


def facility(rows, visit=None):
    return pricing.facility_estimate(SITE, rows, HOURS, visit or stay())


class MeterRules(unittest.TestCase):
    def test_minute_before_at_after_each_window(self):
        for at, expected in [
            ("08:59", 0), ("09:00", .05), ("09:01", .05),
            ("17:59", .05), ("18:00", .10), ("18:01", .10),
            ("21:59", .10), ("22:00", 0), ("22:01", 0),
        ]:
            with self.subTest(at=at):
                raw = pricing.meter_estimate(meter_bands(), stay(at, 1))
                self.assertEqual(raw["estimated_total_cad"], expected)
                public = pricing.meter_quote(meter_bands(), stay(at, 1))
                self.assertEqual(public["estimated_total_cad"], None if expected else 0)
                if expected:
                    self.assertIsNone(public["breakdown"][0]["amount_cad"])

    def test_waiver_required_and_midnight_merge(self):
        visit = stay("23:50", 20)
        self.assertIsNone(pricing.meter_quote(meter_bands()[:2], visit))
        self.assertFalse(pricing.meter_covers(visit, False))
        quote = pricing.meter_quote(meter_bands(), visit)
        self.assertEqual(len(quote["breakdown"]), 1)
        self.assertEqual(quote["breakdown"][0]["until"], "00:10 (+1 day)")
        self.assertEqual(quote["price_basis"], "off_hours_only")

    def test_contiguous_rate_change_and_stay_limit(self):
        rows = meter_bands()
        quote = pricing.meter_quote(rows, stay("17:50", 20))
        self.assertEqual(quote["estimated_total_cad"], 1.5)
        self.assertEqual([p["rate_id"] for p in quote["breakdown"]], ["day", "night"])
        rows[0]["limit_minutes"] = "15"
        self.assertIsNone(pricing.meter_quote(rows, stay("17:50", 20)))

    def test_absent_conflicting_and_unverified_rates(self):
        self.assertIsNone(pricing.meter_quote([], stay()))
        self.assertIsNone(pricing.meter_quote(meter_bands() * 2, stay()))
        self.assertIsNone(facility([rate(amount="")]))
        self.assertIsNone(facility([rate(), rate(amount="5")]))
        self.assertIsNone(facility([rate(verification_status="Unknown")]))
        self.assertIsNone(facility([rate(upper_amount_cad="7")]))


class FacilityRules(unittest.TestCase):
    def test_empty_window_ending_at_midnight_never_charges_the_next_day(self):
        # A blank start and 00:00 end can produce a zero-length band.
        # A stay crossing that boundary must still be billed continuously.
        for product in ("duration", "first_hour", "flat"):
            with self.subTest(product=product):
                rows = [rate(amount="6"), rate(product, "1", end_local="00:00")]
                quote = facility(rows, stay("23:30", 60))
                self.assertEqual(quote["estimated_total_cad"], 6)
                self.assertEqual([p["rate_id"] for p in quote["breakdown"]], ["hourly"])

    def test_integer_rounding_and_partial_units(self):
        self.assertEqual(pricing.cents("1.005"), 101)
        self.assertEqual(pricing.started_units(61, 60), 2)
        quote = facility([rate(amount="1.29")], stay(minutes=61))
        self.assertEqual(quote["estimated_total_cad"], 2.58)
        self.assertEqual(quote["breakdown"][0]["billed_minutes"], 120)

    def test_daily_cap_reduces_only_confirmed_amounts(self):
        cap = rate("daily_cap", "5", start_local="06:00", end_local="06:00")
        quote = facility([rate(), cap], stay(minutes=180))
        self.assertEqual((quote["estimated_total_cad"], quote["savings_cad"]), (5, 4))
        part = quote["breakdown"][0]
        self.assertEqual((part["rate_id"], part["cap_rate_id"]), ("hourly", "daily_cap"))
        self.assertEqual(part["uncapped_cad"], 9)
        self.assertIsNone(facility([cap]))

    def test_no_double_billing_when_only_cap_changes(self):
        cap = rate("day_cap", "50", start_local="09:00", end_local="10:15")
        quote = facility([rate(), cap], stay("10:00", 30))
        self.assertEqual(quote["estimated_total_cad"], 3)
        self.assertEqual(len(quote["breakdown"]), 1)
        self.assertIn("continuous purchase", quote["warnings"][-1])

    def test_pass_cannot_fill_unpriced_stay_except_early_bird(self):
        ticket = rate("duration", "4", minutes="1440")
        early = rate("early_bird", "4", start_local="08:00", end_local="10:00",
                     days="Mon-Fri", terms="Exit by 18:00")
        self.assertIsNone(facility([ticket]))
        self.assertEqual(facility([early], stay("09:30"))["discount"], "Early bird")
        self.assertIsNone(facility([early], stay("10:00")))
        self.assertEqual(facility([rate(), ticket], stay(minutes=120))["discount"], "24-hour ticket")

    def test_explicit_tax_controls_budgets_and_display(self):
        for code, warning, extra in [("extra", "Tax is extra.", True),
                                     ("check", "Check taxes and fees.", False)]:
            with self.subTest(code=code):
                quote = facility([rate(tax=code)])
                self.assertEqual(quote["warnings"][-1], warning)
                quote["warnings"] = ["Changed wording"]
                self.assertEqual(pricing.tax_extra(quote), extra)
                self.assertEqual(planner.quote_qualifies(quote, ATTRS, 90, {"budget": 3}), not extra)
                row = dict(quote, _distance=100, _range_m=90)
                compact = spot(row, stay(), [], [])
                self.assertEqual(compact.get("tax_extra", False), extra)
                self.assertNotIn("_tax", compact)
        self.assertFalse(pricing.tax_extra({"warnings": ["Tax is extra."]}))

    def test_shifted_quote_must_match_tax_and_filters(self):
        candidate = dict(row={"location_id": "test"}, tax_extra=False, walk_m=90)
        quote = facility([rate(tax="extra")])
        inventory = SimpleNamespace(quote=lambda *_: quote, features={"test": ATTRS})
        self.assertIsNone(planner.shifted_amount(inventory, candidate, stay(), {}, ()))
        candidate["tax_extra"] = True
        self.assertEqual(planner.shifted_amount(inventory, candidate, stay(), {}, ()), 3)
        self.assertIsNone(planner.shifted_amount(inventory, candidate, stay(), {"budget": 5}, ()))

    def test_conflict_hold_and_event_hold(self):
        site = dict(SITE, location_id="a9113")
        quote = pricing.facility_estimate(site, [rate(rate_id="rate_6b21651f837c1aea")], HOURS, stay())
        self.assertEqual(quote["price_basis"], "conflicting_rates")
        self.assertIsNone(quote["estimated_total_cad"])
        visit = Stay(stay().arrival, 60, event="event")
        self.assertIsNone(facility([rate(), rate("event", "", use_policy="hold")], visit))

    def test_stanley_station_schedule_and_day_pass(self):
        station = dict(purchase_check="day_candidate", regular_car_check="check_sign",
                       day_pass_screen="candidate_only", notes="Confirm")
        board = [dict(lot="62", product="Oct " + name, approved_2027_cad=cost, schedule_id=name,
                      source_url="https://example.org/board") for name, cost in (("hourly", "3"), ("day", "6"))]
        visit = stay(minutes=240)
        quote = pricing.park_estimate([], station, visit, board)
        self.assertEqual((quote["discount"], quote["breakdown"][0]["rate_id"]), ("Day pass", "day"))
        for check in ("closure", "disputed"):
            self.assertIsNone(pricing.park_estimate([], dict(station, purchase_check=check), visit, board))
        self.assertIsNone(pricing.park_estimate([], station, stay("22:01"), board))
        excluded = dict(station, day_pass_screen="excluded")
        self.assertEqual(pricing.park_estimate([], excluded, visit, board)["estimated_total_cad"], 12)

    def test_closed_gates_and_whole_stay_offer(self):
        self.assertTrue(hours_ok("i1888", HOURS, stay("22:00")))
        self.assertFalse(hours_ok("i1888", HOURS, stay("22:01")))
        offer = rate("offer", "0", use_policy="conditions_only", limit_minutes="60",
                     start_local="09:00", end_local="11:00")
        self.assertTrue(pricing.benefit(offer, stay(), HOURS))
        self.assertFalse(pricing.benefit(offer, stay("10:01"), HOURS))
        self.assertFalse(pricing.benefit(offer, stay("09:00", 61), HOURS))


class TimeAndPlanning(unittest.TestCase):
    def test_holiday_override_and_year_transition(self):
        visit = stay("23:59", 10, "2026-12-31")
        self.assertTrue(matches("holiday", visit, 1))
        self.assertFalse(matches("Mon-Fri except holidays", visit, 1))
        self.assertFalse(matches("holiday", Stay(visit.arrival + timedelta(days=1), 1, "unknown", False)))
        result = pricing.meter_quote(meter_bands(), visit)
        self.assertEqual(result["estimated_total_cad"], 0)
        self.assertIsNone(facility([rate(expiration_date="2026-12-31")], visit))

    def test_skipped_and_crossing_clock_change(self):
        for at in ("2026-03-08T02:10", "2026-03-08T01:30", "2027-12-31T23:50"):
            with self.subTest(at=at), self.assertRaises(SearchError):
                parse_stay(dict(arrival=at, duration_minutes=120, event="unknown"))

    def test_half_open_boundaries_and_quarter_hours(self):
        offsets, starts = planner.comparison_times([rate(start_local="20:41")], stay("20:07", 30), False)
        self.assertTrue({4, 5, 8, 15, 34}.issubset(offsets))
        self.assertEqual(starts, {20 * 60 + 41})
        self.assertEqual(offsets, sorted(set(offsets)))

    def test_walk_clearance_and_uncertainty(self):
        self.assertTrue(qualifies({"height_m": 1.9, "walk_minutes": 2}, ATTRS, 160, 2))
        self.assertFalse(qualifies({"walk_minutes": 2}, ATTRS, 161, 2))
        self.assertFalse(qualifies({"walk_metres": 200}, ATTRS, None, 2))
        self.assertFalse(qualifies({"height_m": 1.91}, ATTRS, 159, 2))
        self.assertFalse(qualifies({"height_m": 1.5}, dict(ATTRS, clearance_m=None), 100, 2))
        self.assertFalse(qualifies({"known_price": True}, ATTRS, 160, None))
        self.assertFalse(qualifies({"under": True, "budget": 2}, ATTRS, 100, 2))
        self.assertTrue(qualifies({"budget": 2}, ATTRS, 100, 2))

    def test_equal_price_tie_order_and_duplicate_blocks(self):
        rows = [dict(id=key, row={"address": "100 Main St"}, walk=1, walk_m=80,
                     straight=60, cost=2, drive_m=200) for key in ("c", "b", "a")]
        ranked, _, winners = ranking.rank(rows, ranking.weights("balanced"))
        self.assertEqual([r["id"] for r in ranked], ["a", "b", "c"])
        self.assertEqual(set(winners.values()), {"a"})
        self.assertEqual(len(planner.distinct_addresses(ranked, "")), 1)
        self.assertEqual([r["id"] for r in planner.distinct_addresses(ranked, "b")], ["a", "b"])
        ranked[-1]["badges"] = ["Closest"]
        self.assertEqual(len(planner.distinct_addresses(ranked, "")), 2)

    def test_graph_frontage_and_turn_ban(self):
        self.assertEqual(project(49.316, -123.16), (0, 0))
        graph = RoadNetwork(dict(nodes=[[49.28,-123.12], [49.28,-123.119], [49.281,-123.119]],
                                 edges=[(0,1,1,10,"A St","residential"), (1,2,1,20,"B St","residential")],
                                 turns=[(1,10,20,"no_left_turn")]))
        self.assertFalse(graph.turn_ok(1, 0, 0, 1, 2))
        self.assertIsNone(graph.snap(49.28, -123.1195, "Other St", require_street=True))
