"""ParkIO ranking, arrival and local map regressions. These checks need no parking export or network."""
import unittest
from itertools import permutations
from datetime import datetime
from types import SimpleNamespace
from backend.clock import Stay
from backend.search import parse_stay
from backend.server import map_with_context
from backend import planner, ranking, shortlist
from backend.geo import SearchError


def option(key, cost, minutes, metres=None, **extra):
    walk = None if minutes is None else minutes * 80
    straight = metres if metres is not None else (walk or 0)
    return dict(id=key, cost=cost, walk=minutes, walk_m=walk, straight=straight,
                drive_m=1000, range=straight, **extra)


def evaluate(rows, tolerance=ranking.DEFAULT_MINUTES_PER_DOLLAR, order="value", profile="balanced", custom=None):
    return ranking.rank(rows, ranking.weights(profile, custom), order, distance=True,
                        profile=profile, minutes_per_dollar=tolerance)


class ValueTests(unittest.TestCase):
    def test_two_dollars_six_minutes_beats_four_dollars_two_minutes(self):
        rows = [option("near", 4, 2), option("value", 2, 6), option("cheap", 1, 18)]
        for trial in permutations(rows):
            ranked, _, badges = evaluate(trial)
            self.assertEqual(badges, {"Best Value": "value", "Cheapest": "cheap", "Closest": "near"})
            self.assertEqual(ranked[0]["cost"], 2)
            self.assertEqual(ranked[0]["comparison"]["explanation"],
                             "Save $2 by walking 4 extra minutes.")
            self.assertEqual(ranked[0]["comparison"]["reference_walk_minutes"], 2)

    def test_tolerance_and_exact_break_even(self):
        rows = [option("a",4,2),option("b",3,6)]
        self.assertEqual(evaluate(rows)[2]["Best Value"], "b")
        self.assertEqual(evaluate(rows,3)[2]["Best Value"], "a")
        self.assertEqual(evaluate(rows,15)[2]["Best Value"], "b")
        self.assertEqual(evaluate([option("a",4,2),option("b",2,6)],1)[2]["Best Value"], "a")

    def test_distance_before_rounding(self):
        rows=[option("a",4,2),option("b",3,6)]
        rows[0]["walk_m"] -= 3
        self.assertEqual(evaluate(rows)[2]["Best Value"], "a")

    def test_long_walk_requires_larger_savings(self):
        for minutes, penalty in [(0,0), (4,1), (8,2), (9,2.5), (15,5.5), (16,6.5), (30,20.5)]:
            self.assertEqual(ranking.walk_penalty(minutes,4),penalty)
        for start in [1, 9, 14]:
            rows = [option("near",4,start), option("far",3,30)]
            self.assertEqual(evaluate(rows)[2]["Best Value"], "near")
        self.assertEqual(evaluate([option("a",5,1),option("b",0,31)])[2]["Best Value"],"a")

    def test_marginal_tradeoff_uses_total_walk(self):
        for start, tie in [(2,6),(8,10),(15,16),(21,22)]:
            a, b = option("a",4,start), option("b",3,tie)
            self.assertEqual(evaluate([a,b])[2]["Best Value"],"b")
            b["walk_m"] += 1
            self.assertEqual(evaluate([a,b])[2]["Best Value"],"a")

    def test_expensive_outlier_does_not_change_other_scores(self):
        rows = [option("a",4,10),option("b",3,13)]
        result = evaluate(rows)[0]
        before = [(r["id"],r["score"]) for r in result]
        after = evaluate(rows + [option("expensive",90,1)])[0]
        self.assertEqual(before,[(r["id"],r["score"]) for r in after[:2]])

    def test_tied_prices_favour_the_shorter_mapped_walk(self):
        rows = [option("blocked",2,10,80),option("direct",2,4,100),option("missing",2,None,1)]
        result,_,awards=evaluate(rows,order="cheapest")
        self.assertEqual(awards["Cheapest"],"direct")
        self.assertEqual([c["id"] for c in result],["direct","blocked","missing"])

    def test_comparison_is_routed_not_crow_flight(self):
        a=option("close",6,14,15)
        b=option("fast",4,3,80)
        c=option("deal",2.75,4,110)
        rows,_,badges=evaluate([a,b,c])
        self.assertEqual(badges["Closest"],"close")
        self.assertEqual(c["comparison"]["reference_id"],"fast")
        self.assertEqual(c["comparison"]["explanation"],"Save $1.25 by walking 1 extra minute.")
        self.assertNotIn("explanation",a["comparison"])

    def test_unpriced_or_uncertain_cannot_set_reference(self):
        rows=[option("unknown",None,1),option("uncertain",1,1,uncertain=True),
              option("limited",1,1,limited_access=True),option("tax",1,1,tax_extra=True),
              option("eligible",5,5)]
        ordered,_,badges=evaluate(rows)
        self.assertEqual(set(badges.values()),{"eligible"})
        self.assertEqual(ordered[-1]["id"],"unknown")
        self.assertTrue(all(r["comparison"] is None for r in rows[:-1]))

    def test_missing_route_is_never_zero(self):
        rows=[option("unrouted",0,None),option("known",4,7)]
        self.assertEqual(evaluate(rows)[2]["Best Value"],"known")
        self.assertIsNone(rows[0]["comparison"])
        self.assertNotIn("Best Value",evaluate(rows[:1])[2])
        self.assertFalse(evaluate([])[2])
        self.assertFalse(evaluate([option("unknown",None,1)])[2])

    def test_real_zero_and_cents(self):
        rows=[option("near",1.10,1),option("waived",0,4)]
        self.assertEqual(evaluate(rows)[0][0]["id"],"waived")
        self.assertEqual(rows[1]["comparison"]["difference_cad"],1.1)
        self.assertIn("$1.10",rows[1]["comparison"]["explanation"])

    def test_explicit_sorts_and_profiles(self):
        rows=[option("near",4,2),option("value",2,6),option("cheap",1,18)]
        for sort, winner in (("cheapest","cheap"),("nearest","near"),("walk","near"),("value","value")):
            self.assertEqual(evaluate(rows,order=sort)[0][0]["id"],winner)
        rows[1]["drive_m"]=1
        self.assertEqual(evaluate(rows,order="drive")[0][0]["id"],"value")
        self.assertEqual(evaluate(rows,profile="walking")[0][0]["id"],"near")
        self.assertEqual(evaluate(rows,profile="money")[0][0]["id"],"cheap")
        self.assertEqual(evaluate(rows,profile="custom",custom=dict(
            cost=0, walk=100, availability=0, drive=0))[0][0]["id"],"near")

    def test_no_false_vacancy_or_price_change(self):
        rows=[option("near",4,1),option("far",2,4)]
        _,weights,_=evaluate(rows)
        self.assertEqual(weights["availability"],0)
        self.assertEqual([r["cost"] for r in rows],[4,2])
        self.assertAlmostEqual(sum(weights.values()),1)

    def test_preference_default_validation(self):
        self.assertEqual(planner.parse({})["minutes_per_dollar"],4)
        for value in (1,5,10,15,30):
            self.assertEqual(planner.parse({"minutes_per_dollar":value})["minutes_per_dollar"],value)
        for bad in (True,False,0,-1,31,1.5,None,"10",float("nan")):
            with self.assertRaises(SearchError):
                planner.parse({"minutes_per_dollar":bad})


class PlannerTests(unittest.TestCase):
    def test_value_default_and_explicit_choice(self):
        request = {}
        planner.parse(request)
        self.assertEqual(request["sort"], "value")
        self.assertEqual(request["limit"], 10)
        rows = [option("short", 4, 2), option("deal", 2, 6), option("far", 1, 18)]
        self.assertEqual(ranking.rank(rows, ranking.weights("balanced"))[0][0]["id"], "deal")
        for order in planner.SORTS:
            request = {"sort": order}
            planner.parse(request)
            self.assertEqual(request["sort"], order)

    def test_budget_section_does_not_duplicate_the_first_eight_or_later_pages(self):
        def spot(i,cost,walk):
            return option(str(i),cost,walk,row={"address":f"{i} Example St"})
        head=[spot(i,2+i/20,2+i/3) for i in range(8)]
        tail=[spot(i,3+i/10,i) for i in range(8,25)] + [spot(25,1,23), spot(26,0,28)]
        rows, ids = planner.value_lineup(head+tail)
        self.assertEqual(rows[:8],head)
        self.assertEqual([r["id"] for r in rows[8:10]],["26","25"])
        self.assertEqual(ids,{"25","26"})
        self.assertEqual(rows[10:],tail[:-2])
        self.assertEqual(len({r["id"] for r in rows}),len(head)+len(tail))

    def test_budget_section_requires_distinct_comparable_stays(self):
        def spot(key,price,walk,address,**kwargs):
            return option(key,price,walk,row={"address":address},**kwargs)
        head=[spot(str(i),2,2,f"{i} Example Street") for i in range(8)]
        tail=[spot("same",0,8,"1 Example St, Vancouver, BC"),
              spot("tax",0,8,"Tax Ave",tax_extra=True),
              spot("limited",0,10,"Limited Rd",limited_access=True),
              spot("long",1,20,"West St"),spot("short",1,11,"West Street"),
              spot("next",1.5,12,"Next Ave"),spot("unknown",None,8,"Unknown St")]
        rows,ids=planner.value_lineup(head+tail)
        self.assertEqual(ids,{"short","next"})
        self.assertEqual(rows[8:10],[tail[4],tail[5]])
        self.assertEqual(len(rows),len(head+tail))
        self.assertEqual(planner.value_lineup(head[:5]),(head[:5],set()))
        self.assertEqual(planner.value_lineup(head+tail[:3])[1],set())
        self.assertEqual(planner.value_lineup(head+[tail[5]])[1],{"next"})

    def test_single_spot_time_preview_preserves_explicit_limit(self):
        req={"limit":1,"focus":"a"}
        settings=planner.parse(req)
        self.assertEqual((req["limit"],settings["focus"]),(1,"a"))

    def test_community_price_reason_uses_billed_units_and_caps(self):
        rate={"rate_id":"hourly","product":"hourly","amount_cad":"3.25"}
        item=dict(estimated_total_cad=6.50,breakdown=[dict(rate_id="hourly",
                  billed_minutes=120,stay_minutes=90,billing_unit_minutes=60)])
        reason=planner.rate_reason(item,[rate])
        self.assertIn("$3.25 per hour",reason)
        self.assertIn("2 hours billed",reason)
        self.assertNotIn("$3.25",planner.rate_reason(dict(item,estimated_total_cad=5),[rate]))
        cap=dict(item,discount="Evening cap applied",savings_cad=3.25)
        self.assertIn("cap",planner.rate_reason(cap,[rate]))
        self.assertIn("early bird",planner.rate_reason(dict(item,discount="Early bird"),[]))
        self.assertIn("flat",planner.rate_reason(item,[dict(rate,product="evening_flat")]))
        self.assertEqual(planner.rate_reason({"reported_terms":"Free forever"},[]),
                         "Regular parking rate for your stay.")

    def test_offers_get_the_same_walk_basis_as_nearby(self):
        site={"latitude":49.28,"longitude":-123.11}
        original=dict(site,distance_km=8.8)
        walks=SimpleNamespace(describe=lambda row,path:dict(minutes=6,metres=450,basis="street_estimate"))
        planner.tip_distance(original,walks,(49.281,-123.112))
        self.assertEqual(original["walk"]["distance_km"],0.45)
        self.assertEqual(original["walk"]["minutes"],6)
        walks.describe=lambda row,path:dict(basis="unavailable")
        planner.tip_distance(original,walks,(49.281,-123.112))
        self.assertNotIn("minutes",original["walk"])
        self.assertGreater(original["straight_line_m"],0)
        self.assertLess(original["straight_line_m"],500)

    def test_eligible_offer_survives_a_long_list_of_closer_reports(self):
        records=[dict(address=f"{i} Grove Rd",_distance=i,_range_m=i,
                 topic="possible_free_curb",source_url="https://example.org") for i in range(1,8)]
        offer=dict(address="8 Grove Rd",offer_id="offer",_distance=80,_range_m=80)
        bins=dict(paid=[],no_meter_fee=[],event_rates=[],conditional_free=[offer],
                  check_price=[],community_tips=records)
        _,tips=shortlist.pick(bins,dict(limit=10,sort="value",include_tips=True))
        self.assertEqual(tips[0],offer)
        self.assertEqual(shortlist.tip(tips[1])["topic"],"possible_free_curb")

    def evening(self, start=20, calendar=(), amount=0, basis="off_hours_only", stay_minutes=120):
        def quote(key, stay, station):
            self.assertEqual((key, station, stay.duration), ("meter", None, stay_minutes))
            return dict(estimated_total_cad=amount if stay.start == 1320 else 4,
                        warnings=[], price_basis=basis if stay.start == 1320 else "paid")

        site = dict(cost=4, tax_extra=False, uncertain=False, walk_m=240, row=dict(location_id="meter"))
        engine = SimpleNamespace(rates={"meter": []}, free_meters={"meter"}, calendar=calendar,
                                 features={"meter": {}}, _price=quote)
        stay = Stay(datetime(2027, 6, 10, start), stay_minutes)
        curve = planner.alternatives(engine, site, stay, {}, parse_stay)
        return planner.later_saving(site, curve)

    def test_four_dollar_evening_saving_retains_stay(self):
        self.assertEqual(self.evening(), dict(arrival="2027-06-10T22:00", arrive_at="22:00",
                         wait_minutes=120, estimated_total_cad=0, savings_cad=4))
        self.assertEqual(self.evening(12)["wait_minutes"], 600)
        self.assertIsNone(self.evening(22))
        self.assertEqual(self.evening(stay_minutes=720, amount=1.75, basis="paid")["savings_cad"], 2.25)

    def test_no_unconfirmed_or_blocked_savings(self):
        self.assertIsNone(self.evening(amount=None))
        self.assertIsNone(self.evening(amount=0, basis="conditions_only"))
        for key in ("closed_ids", "event_rate_ids"):
            event = dict(start=datetime(2027, 6, 10, 23), end=datetime(2027, 6, 11),
                         closed_ids=set(), event_rate_ids=set())
            event[key].add("meter")
            self.assertIsNone(self.evening(calendar=[event]))

    def test_later_choices_require_real_improvement(self):
        site = dict(cost=4.10, uncertain=False)
        curve = [dict(offset=i, total=c, arrival="2027-06-10T"+t) for i,c,t in
                 [(-15,0,"19:45"),(0,4.10,"20:00"),(15,None,"20:15"),(30,4.10,"20:30")]]
        self.assertIsNone(planner.later_saving(site, curve))
        curve.extend([dict(offset=120, total=1.05, arrival="2027-06-10T22:00"),
                      dict(offset=60, total=1.05, arrival="2027-06-10T21:00")])
        result = planner.later_saving(site, curve)
        self.assertEqual((result["savings_cad"], result["wait_minutes"]), (3.05, 60))
        self.assertIsNone(planner.later_saving(dict(site, uncertain=True), curve))
        self.assertIsNone(planner.later_saving(dict(site, cost=None), curve))

    def test_arrival_choices_keep_only_new_lows_in_order(self):
        site = dict(cost=8, uncertain=False)
        points = [(0, 8), (15, 7), (30, 7), (45, 7.25), (60, 4), (90, None), (105, 1), (120, 0)]
        curve = [dict(offset=t, total=amount, arrival=f"2027-02-04T{20+t//60:02}:{t%60:02}")
                 for t, amount in reversed(points)]
        savings = planner.saving_steps(site, curve)
        self.assertEqual([(p["arrive_at"], p["savings_cad"]) for p in savings],
                         [("20:15", 1), ("21:00", 4), ("21:45", 7), ("22:00", 8)])
        self.assertEqual(savings[-1], planner.later_saving(site, curve))
        self.assertFalse(planner.saving_steps(dict(site, tax_extra=True), curve))

    def test_custom_minutes_include_quarter_hours_and_keep_event_and_stay(self):
        def quote(key, stay, station):
            self.assertEqual((key, station, stay.duration, stay.event), ("lot", "east", 90, "event"))
            return dict(warnings=[], estimated_total_cad=5, price_basis="paid")
        engine = SimpleNamespace(rates={"lot": []}, free_meters=set(), calendar=(),
                                 features={"lot": {}}, _price=quote)
        site = dict(row=dict(location_id="lot", station_id="east"), tax_extra=False, walk_m=240)
        stay = Stay(datetime(2027, 2, 4, 20, 7), 90, "event")
        curve = planner.alternatives(engine, site, stay, {}, parse_stay)
        self.assertTrue({"20:07", "20:15", "20:22", "21:00", "21:45", "22:00"}.issubset(
            p["arrival"][11:] for p in curve))
        self.assertEqual(len(curve), len({p["offset"] for p in curve}))

    def test_compare_other_spots_only_with_like_for_like_quotes(self):
        def spot(key, cost, walk, **extra):
            return option(key, cost, walk, row={"address": key+" St"}, **extra)
        pick = spot("current", 7.25, 5)
        rows = [pick, spot("cheap", 2, 9), spot("close", 4.10, 3), spot("higher", 8, 2),
                spot("unknown", None, 6), spot("limited", 0, 4, limited_access=True),
                spot("tax", 1, 1, tax_extra=True), spot("no-route", 1, None)]
        offers = planner.cheaper_spots(pick, rows)
        self.assertEqual([(r["id"], r["savings_cad"]) for r in offers],
                         [("cheap", 5.25), ("close", 3.15)])
        self.assertEqual(planner.cheaper_spots(dict(pick, uncertain=True), rows), [])
        self.assertEqual(planner.cheaper_spots(rows[1], rows), [])

    def test_meter_without_waiver_and_end_of_calendar(self):
        def quote(key, stay, station):
            return dict(warnings=[], estimated_total_cad=2, price_basis="paid")
        engine = SimpleNamespace(rates={"meter": []}, free_meters=set(), meters={"meter"},
                                 calendar=(), features={"meter": {}}, _price=quote)
        site = dict(row=dict(location_id="meter"), tax_extra=False, walk_m=80)
        stay = Stay(datetime(2027, 12, 31, 21), 45)
        curve = planner.alternatives(engine, site, stay, {}, parse_stay)
        self.assertTrue(all(p["arrival"] <= "2027-12-31T21:15" for p in curve))
        engine.free_meters.add("meter")
        curve = planner.alternatives(engine, site, stay, {}, parse_stay)
        self.assertTrue(all(p["arrival"] <= "2027-12-31T23:15" for p in curve))
        self.assertTrue(any(p["arrival"] == "2027-12-31T22:00" for p in curve))

    def test_bridge_context_preserves_land_and_roads(self):
        base = {"paths": {"land": "M0 0L0 100L100 0Z"}, "labels": []}
        roads = SimpleNamespace(xy=[(1316,466), (2118,-867), (4364,4310), (4530,4340)],
                                edges=[(0,1,3,0,"Lions Gate Bridge","trunk"),
                                       (2,3,3,1,"Georgia Viaduct","primary"),
                                       (3,2,3,2,"Prior Street","primary")])
        mapped = map_with_context(SimpleNamespace(base_map=base, roads=roads))
        self.assertNotIn("surroundings", base)
        self.assertEqual(mapped["paths"], base["paths"])
        self.assertEqual(mapped["surroundings"]["crossing"].count("M"), 2)
        self.assertIn("L4530.0 4340.0", mapped["surroundings"]["crossing"])
        self.assertEqual(mapped["labels"][0][3], "Lions Gate Bridge")
        self.assertEqual(len(roads.edges), 3)


if __name__ == "__main__":
    unittest.main()
