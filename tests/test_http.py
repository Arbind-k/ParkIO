"""Exercise the real loopback handler, including its explicit ES module allowlist."""

from concurrent.futures import ThreadPoolExecutor
import http.client
import json
import re
import subprocess
import sys
import threading
import unittest

from backend import HERE
from backend.search import Engine
from backend.server import MAX_BODY, STATIC, make_server
from test_snapshot import QUERY


class HttpTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = make_server(Engine(), port=0)
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.thread.join(timeout=5)
        cls.server.server_close()

    def call(self, path, method="GET", body=None, mime="application/json"):
        connection = http.client.HTTPConnection(*self.server.server_address, timeout=25)
        try:
            if isinstance(body, (list, dict)):
                body = json.dumps(body)
            connection.request(method, path, body=body, headers={"Content-Type": mime})
            response = connection.getresponse()
            payload = response.read()
            self.assertEqual(response.getheader("Cache-Control"), "no-store")
            self.assertEqual(response.getheader("Referrer-Policy"), "no-referrer")
            self.assertEqual(response.getheader("X-Content-Type-Options"), "nosniff")
            self.assertIn("default-src 'self'", response.getheader("Content-Security-Policy"))
            if payload and response.headers.get_content_type() == "application/json":
                payload = json.loads(payload)
            return response.status, response.headers, payload
        finally:
            connection.close()

    def test_health_and_map(self):
        status, _, health = self.call("/api/health")
        self.assertEqual(status, 200)
        self.assertFalse(health["live_availability"])
        self.assertFalse(health["sign_ocr"])
        self.assertFalse(health["calendar_loaded"])
        status, _, city = self.call("/api/map")
        self.assertEqual(status, 200)
        self.assertIn("land", city["paths"])
        self.assertTrue(city["surroundings"]["crossing"])

    def test_suggest_search_and_ambiguous_response(self):
        status, _, result = self.call("/api/suggest?q=Rogers")
        self.assertEqual(status, 200)
        self.assertIn("Rogers Arena", [r["label"] for r in result["suggestions"]])
        self.assertEqual(self.call("/api/suggest?q=a")[2]["suggestions"], [])
        self.assertEqual(self.call("/api/suggest?q=a&q=b")[0], 400)
        status, _, plan = self.call("/api/search", "POST", dict(QUERY, view="planner"))
        self.assertEqual(status, 200)
        self.assertEqual(plan["total"], 235)
        status, _, ambiguous = self.call("/api/search", "POST", dict(QUERY, address="Vancouver Convention Centre"))
        self.assertEqual(status, 409)
        self.assertGreaterEqual(len(ambiguous["suggestions"]), 2)

    def test_methods_and_disabled_sign_ocr(self):
        for path, method, expected in [("/api/sign", "POST", 403), ("/api/search", "GET", 405),
                                       ("/api/sign", "GET", 405), ("/api/map", "PUT", 405),
                                       ("/api/health", "POST", 405), ("/missing", "DELETE", 404),
                                       ("/../data/parking_rates.csv", "GET", 404),
                                       ("/api/search?x=1", "POST", 400)]:
            with self.subTest(method=method, path=path):
                status, headers, result = self.call(path, method, {})
                self.assertEqual(status, expected)
                self.assertEqual(set(result), {"error", "suggestions"})
                if expected == 405:
                    allow = "POST" if path in ("/api/search", "/api/sign") else "GET"
                    self.assertEqual(headers["Allow"], allow)

    def test_nonlocal_sign_flag_rejected_before_binding(self):
        result = subprocess.run([sys.executable, "-B", "-m", "backend", "--host", "0.0.0.0",
                                 "--sign-ocr", "--port", "0"], cwd=HERE.parent,
                                capture_output=True, timeout=8, text=True)
        self.assertEqual(result.returncode, 2)
        self.assertIn("loopback", result.stderr)

    def test_malformed_bodies_limits_and_headers(self):
        for raw in (b"{", b'{"a":1,"a":2}', b'{"a":NaN}', b'{"a":1e999}', b'\xff'):
            with self.subTest(body=raw):
                status, _, result = self.call("/api/search", "POST", raw)
                self.assertEqual((status, result), (400, {"error": "Malformed JSON.", "suggestions": []}))
        self.assertEqual(self.call("/api/search", "POST", " " * (MAX_BODY + 1))[0], 413)
        self.assertEqual(self.call("/api/search", "POST", "{}", "text/plain")[0], 415)
        self.assertEqual(self.call("/api/search", "POST", [1])[0], 400)
        for lengths, expected in [([], 411), (["2","2"], 411), (["unknown"], 400)]:
            with self.subTest(lengths=lengths):
                conn = http.client.HTTPConnection(*self.server.server_address, timeout=5)
                try:
                    conn.putrequest("POST", "/api/search")
                    conn.putheader("Content-Type", "application/json")
                    for value in lengths:
                        conn.putheader("Content-Length", value)
                    conn.endheaders()
                    response = conn.getresponse()
                    self.assertEqual(response.status, expected)
                    response.read()
                finally:
                    conn.close()

    def test_all_static_imports_reachable_and_acyclic(self):
        status, _, html = self.call("/")
        self.assertEqual(status, 200)
        self.assertLess(html.index(b'/theme.js'), html.index(b'rel="stylesheet"'))
        self.assertEqual(html.count(b'type="module"'), 1)
        visited = set()

        def visit(path, ancestors):
            self.assertNotIn(path, ancestors, f"Import cycle {ancestors} -> {path}")
            if path in visited:
                return
            status, headers, raw = self.call(path)
            self.assertEqual(status, 200, path)
            self.assertEqual(headers.get_content_type(), "text/javascript")
            visited.add(path)
            for child in re.findall(r'from "\.(/[^"]+\.js)"', raw.decode()):
                visit(child, (*ancestors, path))

        for script in re.findall(r'<script[^>]* src="([^"]+)"', html.decode()):
            visit(script, ())
        expected = {"/" + p.name for p in (HERE / "static").glob("*.js")}
        self.assertEqual(visited, expected)
        self.assertEqual(visited, {name for name in STATIC if name.endswith(".js")})
        self.assertEqual(self.call("/unregistered.js")[0], 404)

    def test_concurrent_searches_share_no_request_data(self):
        def send(query):
            status, _, data = self.call("/api/search", "POST", query)
            self.assertEqual(status, 200)
            data.pop("calculation_ms", None)
            return data

        queries = [dict(QUERY, view="planner", filters={"budget": 2}),
                   dict(QUERY, view="compact", sort="walk"),
                   dict(QUERY, address="BC Place", duration_minutes=60)]
        expected = [send(query) for query in queries]
        with ThreadPoolExecutor(max_workers=6) as pool:
            actual = list(pool.map(send, queries * 3))
        self.assertEqual(actual, expected * 3)
