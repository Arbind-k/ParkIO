"""Same-origin local HTTP API. No geocoding requests leave this process."""

from __future__ import annotations

import json
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit

from .search import HERE, Engine, SearchError

MAX_BODY = 16384
STATIC = {
    "/": ("index.html", "text/html"),
    "/app.js": ("app.js", "text/javascript"),
    "/style.css": ("style.css", "text/css"),
}


def encode(value):
    return json.dumps(
        value, ensure_ascii=False, allow_nan=False, separators=(",", ":")
    ).encode("utf-8")


def make_server(engine: Engine, host="127.0.0.1", port=8000):
    assets = {
        url: ((HERE / "static" / name).read_bytes(), kind)
        for url, (name, kind) in STATIC.items()
    }
    assets["/api/map"] = (encode(engine.base_map), "application/json")

    class Handler(BaseHTTPRequestHandler):
        server_version = "ParkIO/1.0"

        def setup(self):
            super().setup()
            self.connection.settimeout(15)

        def log_message(self, *_):
            # Neither typed suggestions nor search locations belong in an access log.
            pass

        def send(self, status, body, kind="application/json"):
            self.send_response(status)
            self.send_header("Content-Type", kind + "; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header(
                "Content-Security-Policy",
                "default-src 'self'; img-src 'self' data:; object-src 'none'; frame-ancestors 'none'; base-uri 'none'",
            )
            self.end_headers()
            self.wfile.write(body)

        def get(self):
            try:
                url = urlsplit(self.path)
            except ValueError:
                raise SearchError("Invalid URL.") from None
            if url.path in assets:
                self.send(200, *assets[url.path])
                return
            if url.path == "/api/health":
                data = engine.metadata()
            elif url.path == "/api/suggest":
                if len(url.query) > 2048:
                    raise SearchError("Query is too long.")
                q = parse_qs(url.query).get("q", [""])[0]
                if len(q) > 180:
                    raise SearchError("Query is too long.")
                data = {
                    "suggestions": engine.places.suggest(q)
                    if len(q.strip()) >= 2
                    else []
                }
            elif url.path == "/api/search":
                raise SearchError("Use POST with a JSON body.", 405)
            else:
                raise SearchError("Endpoint not found.", 404)
            self.send(200, encode(data))

        def post(self):
            if self.path != "/api/search":
                raise SearchError("Endpoint not found.", 404)
            if self.headers.get_content_type() != "application/json":
                raise SearchError("Send application/json.", 415)
            if (
                self.headers.get("Transfer-Encoding")
                or len(self.headers.get_all("Content-Length", [])) != 1
            ):
                raise SearchError("A single Content-Length is required.", 411)
            try:
                n = int(self.headers["Content-Length"])
            except ValueError:
                raise SearchError("Invalid Content-Length.") from None
            if n > MAX_BODY:
                raise SearchError("Request exceeds 16 KiB.", 413)
            if n <= 0:
                raise SearchError("Send a JSON object.")
            try:
                query = json.loads(self.rfile.read(n).decode("utf-8"))
            except (ValueError, RecursionError):
                raise SearchError("Malformed JSON.") from None
            self.send(200, encode(engine.search(query)))

        def handle_request(self, method):
            try:
                method()
            except SearchError as error:
                self.send(
                    error.status,
                    encode({"error": str(error), "suggestions": error.choices}),
                )
            except (BrokenPipeError, ConnectionResetError, TimeoutError):
                self.close_connection = True
            except Exception as error:
                print("Search failed.", type(error).__name__, file=sys.stderr)
                self.send(
                    500,
                    encode(
                        {"error": "Search failed. Check the local data and server."}
                    ),
                )

        def do_GET(self):
            self.handle_request(self.get)

        def do_POST(self):
            self.handle_request(self.post)

    return ThreadingHTTPServer((host, port), Handler)
