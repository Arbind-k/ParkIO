"""Exercise optional adapters and failure boundaries without fitting invented observations."""
import http.client
import json
import shutil
import threading
import unittest
from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from backend import observations as obs, signs
from backend.search import Engine, SearchError, parse_stay, DEFAULTS
from backend.server import make_server
from backend.tools.availability import research_probability, run


def record(**changes):
    return dict(observation_id="test",parking_location_id="i1888",
                observed_at="2025-01-01T10:00Z",received_at="2025-01-01T10:01Z",
                source_type="sensor",source_identifier="qa",verification_status="verified",
                availability_status="available",available_spaces=1,total_capacity=12) | changes


class ObservationTests(unittest.TestCase):
    def test_missing_and_invalid_signals(self):
        for change in [dict(source_type="prediction"),dict(available_spaces=-1),dict(available_spaces=True),
                       dict(available_spaces=20),dict(availability_status="full"),dict(observation_confidence=1.1),
                       dict(expires_at="2024-01-01T00:00Z"),dict(observed_at="2025-01-01T11:00Z"),
                       dict(observed_at="2025-01-01T10:00"),dict(parking_location_id="unknown"),
                       dict(outcome=1),dict(availability_status="partial",total_capacity=None)]:
            with self.subTest(change=change),self.assertRaises(ValueError):
                obs.validate(record(**change),{"i1888"})

    def test_no_community_or_unknown_labels(self):
        examples=[record(source_type="community"),record(verification_status="unverified"),
                  record(availability_status="unknown",available_spaces=None)]
        self.assertEqual(list(obs.examples(examples)),[])
        self.assertEqual(len(list(obs.examples([record(),record(observation_id="second")]))),1)
        self.assertFalse(list(obs.examples([record(),record(availability_status="full",available_spaces=0)])))

    def test_time_splits_and_late_labels(self):
        rows=[dict(target=i,received=i+1,y=i%2) for i in range(20)]
        groups=obs.partitions(rows)
        self.assertLess(max(r["received"] for r in groups[0]),min(r["target"] for r in groups[1]))
        self.assertTrue(obs.readiness(groups))
        self.assertEqual(len(obs.temporal(1700000000)),8)

    def test_refuses_empty_data_and_repeated_ids(self):
        with TemporaryDirectory() as d:
            root=Path(d)
            p=root/"empty.jsonl"
            p.write_text("")
            r=run(p,root/"new",type("Fake",(),{"locations":set()})())
            self.assertFalse(r["publish"])
            self.assertFalse((root/"new/candidate.json").exists())
            p.write_text((json.dumps(record())+"\n")*2)
            with self.assertRaises(ValueError):
                list(obs.read(p,{"i1888"}))

    def test_shadow_abstention(self):
        self.assertIsNone(research_probability({"sites":[]},"i1888",1700000000))

    def test_threshold_and_calendar(self):
        self.assertEqual(obs.validate(record(availability_status="partial"),{"i1888"})["available_spaces"],1)
        self.assertEqual(obs.temporal(datetime(2026,12,25,18,tzinfo=timezone.utc).timestamp())[-1],1)


class OCRTests(unittest.TestCase):
    def test_invalid_image_and_timeout(self):
        with self.assertRaises(SearchError):
            signs.extract(b"",100,100)
        with patch("backend.signs.subprocess.run",side_effect=OSError):
            with self.assertRaises(SearchError) as failure:
                signs.extract(bytes(10000),100,100)
            self.assertEqual(failure.exception.status,503)

    @unittest.skipUnless(shutil.which("tesseract"),"Optional local Tesseract is unavailable")
    def test_low_quality_is_rejected(self):
        with self.assertRaises(SearchError) as failure:
            signs.extract(bytes(10000),100,100)
        self.assertEqual(failure.exception.status,422)


class PlannerHTTP(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.e=Engine()
        cls.server=make_server(cls.e,port=0)
        cls.thread=threading.Thread(target=cls.server.serve_forever,daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.thread.join(3)

    def call(self,path,body,code,method="POST"):
        c=http.client.HTTPConnection("127.0.0.1",self.server.server_port,timeout=10)
        try:
            c.request(method,path,body,{"Content-Type":"application/json"})
            reply=c.getresponse()
            result=reply.read()
            self.assertEqual(reply.status,code,result[:150])
            self.assertNotIn(b"Traceback",result)
            return result
        finally:
            c.close()

    def test_bad_fields_and_methods(self):
        for data in ['{"view":"planner","filters":{"budget":1e999}}',
                     '{"view":"planner","filters":{"budget":true}}',
                     '{"view":"planner","weights":{"x":1},"address":"BC Place"}',
                     '{"view":"planner","filters":{"type":"\\ud800"}}',
                     '{"view":"planner","filters":{"budget":0,"budget":1}}']:
            self.call("/api/search",data,400)
        self.call("/api/sign","{}",403)
        self.call("/api/sign",None,405,"GET")
        self.call("/api/search",None,405,"TRACE")
        self.call("/api/search","x"*16385,413)

    def test_static_assets_and_calendar_health(self):
        for name in ("app.js","map.js","controls.js","personal.js","tools.js","planner.css"):
            self.assertGreater(len(self.call("/"+name,None,200,"GET")),100)
        meta=json.loads(self.call("/api/health",None,200,"GET"))
        self.assertFalse(meta["live_availability"] or meta["sign_ocr"])
        self.assertTrue(meta["vancouver_offsets"])

    def test_separate_requests_dont_mutate_cache(self):
        q=dict(address="Rogers Arena",view="planner",arrival="2026-12-28T10:00")
        r=self.e.search(q)
        r["options"][0]["details"]["charges"][0]["amount_cad"]=-1
        r["options"][0]["details"]["warnings"].clear()
        second=self.e.search(q)
        self.assertGreater(second["options"][0]["details"]["charges"][0]["amount_cad"],0)
        self.assertTrue(second["options"][0]["details"]["warnings"])
        self.assertLessEqual(self.e._drive.cache_info().currsize,3)

    def test_upcoming_curve_never_recommends_past_times(self):
        q=dict(view="planner",address="BC Place",arrival="2026-12-28T12:15")
        with patch("backend.planner.local_now",return_value=datetime(2026,12,28,12,10)):
            r=self.e.search(q)
        self.assertTrue(all(p["offset"]>=0 for o in r["options"] for p in o["alternatives"]))

    def test_eligible_route_and_filters_on_boundary(self):
        q=dict(view="planner",address="Rogers Arena",arrival="2026-12-28T10:00",sort="nearest")
        from backend.geo import metres
        from backend.integrity import coordinates
        r=self.e.search(q)
        o=r["options"][0]
        radius=metres(coordinates(o),coordinates(r["destination"]))/1000
        self.assertTrue(self.e.search(q|{"radius_km":radius})["total"])
        self.assertFalse(self.e.search(q|{"radius_km":radius-.000001})["total"])

    def test_stay_expiry_on_both_edges(self):
        for at in ("2026-03-08T01:30","2026-03-08T02:59","2027-12-31T23:00"):
            with self.assertRaises(SearchError):
                parse_stay(DEFAULTS|{"arrival":at})


class OptionalServices(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.engine = Engine()

    def test_startup_options_and_missing_calendar_fallback(self):
        from backend import __main__ as cli
        import contextlib
        import io
        from unittest.mock import MagicMock
        server = MagicMock()
        log = io.StringIO()
        with TemporaryDirectory() as temp, contextlib.redirect_stdout(log), \
                patch.object(cli, "Engine", return_value=self.engine), \
                patch.object(cli, "make_server", return_value=server) as factory, \
                patch("sys.argv", ["backend", "--port", "8123", "--events", str(Path(temp) / "missing.json")]):
            cli.main()
        self.assertIn("Manual event mode remains available", log.getvalue())
        server.__enter__.return_value.serve_forever.assert_called_once()
        factory.assert_called_once_with(self.engine, "127.0.0.1", 8123, sign_ocr=False)
        self.assertFalse(self.engine.calendar)

    def test_reject_nonlocal_ocr_and_missing_export(self):
        from backend import __main__ as cli
        from contextlib import redirect_stderr
        import io
        for flags in (["--sign-ocr","--host","0.0.0.0"], ["--data-root","backend"]):
            with patch("sys.argv", ["backend"]+flags),redirect_stderr(io.StringIO()),self.assertRaises(SystemExit) as ex:
                cli.main()
            self.assertEqual(ex.exception.code,2)

    def test_calendar_override_and_invalid_records(self):
        from backend import events
        base = dict(name="Test fixture", venue="Rogers Arena", source="https://example.org",
                    start="2026-12-28T11:55",end="2026-12-28T12:00",updated="2026-12-22T14:47",
                    event_rate_ids=["i1888"])
        with TemporaryDirectory() as temp:
            path=Path(temp)/"calendar.json"
            for item in (None, dict(), base|dict(end=None), base|dict(end=base["start"]),
                         base|dict(start="2026-12-28T11:55:01"),base|dict(closed_ids=["bad"])):
                path.write_text(json.dumps([item]))
                with self.assertRaises(ValueError):
                    events.load(path,self.engine)
            path.write_text(json.dumps([base]))
            with patch.object(self.engine, "calendar", events.load(path,self.engine)):
                q=dict(address="Rogers Arena",arrival="2026-12-28T10:00",view="planner",focus="i1888")
                r=self.engine.search(q)
                item=next(o for o in r["options"] if o["id"]=="i1888")
                self.assertIsNone(item["estimated_total_cad"])
                self.assertFalse(item["badges"])
                self.assertIsNone(next(p for p in item["alternatives"] if not p["offset"])["total"])
                self.assertNotIn("i1888", [o["id"] for o in self.engine.search(q|dict(filters={"budget":20}))["options"]])

    def test_ocr_transport_requires_bounded_raw_pixels(self):
        with make_server(self.engine, port=0,sign_ocr=True) as server:
            worker=threading.Thread(target=server.serve_forever,daemon=True)
            worker.start()
            try:
                for content,width,code in (("image/png","100",415),("application/octet-stream","x",400),
                                           ("application/octet-stream","1750",413),("application/octet-stream","100",200)):
                    c=http.client.HTTPConnection("127.0.0.1",server.server_port,timeout=8)
                    try:
                        with patch("backend.signs.extract",return_value={"text":"TEST ONLY"}) as extract:
                            c.request("POST","/api/sign",bytes(10000),{"Content-Type":content,"X-Width":width,"X-Height":"100"})
                            reply=c.getresponse()
                            body=json.loads(reply.read())
                            self.assertEqual(reply.status,code)
                            self.assertEqual(extract.called,code==200)
                            if code==200:
                                self.assertEqual(body["text"],"TEST ONLY")
                    finally:
                        c.close()
            finally:
                server.shutdown()
                worker.join(3)
