"""Same-origin local HTTP API. No geocoding requests leave this process."""

from __future__ import annotations

import ipaddress
import json
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import BoundedSemaphore
from urllib.parse import parse_qs, urlsplit

from . import HERE, signs
from .map_context import map_with_context
from .search import Engine, SearchError

MAX_BODY = 16384
STATIC = {
    "/": ("index.html", "text/html"),
    **{
        f"/{name}.js": (f"{name}.js", "text/javascript")
        for name in (
            "theme", "app", "api", "basemap", "cards", "community", "controls", "format", "map",
            "personal", "reports", "results", "savings", "search", "selection", "sheet",
            "state", "storage", "suggestions", "time", "tools", "ui",
        )
    },
    "/planner.css": ("planner.css", "text/css"),
    "/style.css": ("style.css", "text/css"),
}


def encode(value):
    return json.dumps(
        value, ensure_ascii=False, allow_nan=False, separators=(",", ":")
    ).encode("utf-8")


class LocalServer(ThreadingHTTPServer):
    """Bound simultaneous workers while absorbing short local connection bursts."""

    request_queue_size = 128

    def __init__(self, *args, **kwargs):
        self.slots = BoundedSemaphore(12)
        super().__init__(*args, **kwargs)

    def process_request(self, request, client_address):
        self.slots.acquire()
        try:
            super().process_request(request, client_address)
        except BaseException:
            self.slots.release()
            raise

    def process_request_thread(self, request, client_address):
        try:
            super().process_request_thread(request, client_address)
        finally:
            self.slots.release()


def _pairs(items):
    obj = {}
    for key, value in items:
        if key in obj:
            raise ValueError("Duplicate field")
        obj[key] = value
    return obj


def _invalid_number(_token):
    raise ValueError("Non-finite number")


def _size_header(headers, name):
    """Accept one unsigned decimal size before reading a request body."""
    values = headers.get_all(name, [])
    if len(values) != 1:
        raise SearchError(f"A single {name} is required.", 411 if name == "Content-Length" else 400)
    value = values[0].strip()
    if len(value) > 20 or not value.isascii() or not value.isdecimal():
        raise SearchError(f"Invalid {name}.")
    return int(value)


def make_server(engine: Engine, host="127.0.0.1", port=8000, *, sign_ocr=False):
    assets = {
        url: ((HERE / "static" / name).read_bytes(), kind)
        for url, (name, kind) in STATIC.items()
    }
    assets["/api/map"] = (encode(map_with_context(engine)), "application/json")

    class Handler(BaseHTTPRequestHandler):
        server_version = "ParkIO/1.0"

        def setup(self):
            super().setup()
            self.connection.settimeout(15)

        def handle(self):
            # A superseded search can disconnect during a normal or error response.
            try:
                super().handle()
            except (ConnectionError, TimeoutError):
                self.close_connection = True

        def log_message(self, *_):
            # Neither typed suggestions nor search locations belong in an access log.
            pass

        def send(self, status, body, kind="application/json"):
            self.send_response(status)
            self.send_header("Content-Type", kind + "; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            if status == 405:
                self.send_header(
                    "Allow",
                    "POST" if self.path.partition("?")[0] in ("/api/search", "/api/sign") else "GET",
                )
            self.send_header("Cache-Control", "no-store")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header(
                "Content-Security-Policy",
                "default-src 'self'; img-src 'self' data:; object-src 'none'; frame-ancestors 'none'; base-uri 'none'",
            )
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(body)

        def unsupported(self):
            path = self.path.partition("?")[0]
            if path in assets or path in ("/api/health", "/api/suggest", "/api/search", "/api/sign"):
                raise SearchError("Unsupported method for this endpoint.", 405)
            raise SearchError("Endpoint not found.", 404)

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
                data["sign_ocr"] = bool(sign_ocr and signs.available())
                data["calendar_loaded"] = bool(engine.calendar)
            elif url.path == "/api/suggest":
                if len(url.query) > 2048:
                    raise SearchError("Query is too long.")
                terms = parse_qs(url.query, keep_blank_values=True).get("q", [""])
                if len(terms) != 1:
                    raise SearchError("Send one destination at a time.")
                q = terms[0]
                if len(q) > 180:
                    raise SearchError("Query is too long.")
                data = {
                    "suggestions": engine.places.suggest(q)
                    if len(q.strip()) >= 2
                    else []
                }
            elif url.path in ("/api/search", "/api/sign"):
                raise SearchError("Use POST with a JSON body.", 405)
            else:
                raise SearchError("Endpoint not found.", 404)
            self.send(200, encode(data))

        def post(self):
            path, separator, _ = self.path.partition("?")
            ocr = path == "/api/sign"
            if not ocr and path != "/api/search":
                self.unsupported()
            if separator:
                raise SearchError("Use a JSON body without query parameters.")
            if ocr and (not sign_ocr or not ipaddress.ip_address(self.client_address[0]).is_loopback):
                raise SearchError("Local sign OCR is disabled.", 403)
            if ocr and self.headers.get_content_type() != "application/octet-stream":
                raise SearchError("Expected a grayscale image.", 415)
            if not ocr and self.headers.get_content_type() != "application/json":
                raise SearchError("Send application/json.", 415)
            if "Transfer-Encoding" in self.headers:
                raise SearchError("A single Content-Length is required.", 411)
            n = _size_header(self.headers, "Content-Length")
            if ocr:
                w = _size_header(self.headers, "X-Width")
                h = _size_header(self.headers, "X-Height")
                if not (100 <= w <= signs.LIMIT and 100 <= h <= signs.LIMIT and w * h == n):
                    raise SearchError("Invalid grayscale image size.", 413)
                self.send(200, encode(signs.extract(self.rfile.read(n), w, h)))
                return
            if n > MAX_BODY:
                raise SearchError("Request exceeds 16 KiB.", 413)
            if n <= 0:
                raise SearchError("Send a JSON object.")
            try:
                raw = self.rfile.read(n)
                if len(raw) != n:
                    raise ValueError("Incomplete body")
                query = json.loads(
                    raw.decode("utf-8"),
                    object_pairs_hook=_pairs,
                    parse_constant=_invalid_number,
                )
                encode(query)  # Reject invalid Unicode and numbers that overflowed during decoding.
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
            except (ConnectionError, TimeoutError):
                raise
            except Exception as error:
                print("Search failed.", type(error).__name__, file=sys.stderr)
                self.send(
                    500,
                    encode(
                        {
                            "error": "Search failed. Check the local data and server.",
                            "suggestions": [],
                        }
                    ),
                )

        def do_GET(self):
            self.handle_request(self.get)

        def do_POST(self):
            self.handle_request(self.post)

        def do_PUT(self):
            self.handle_request(self.unsupported)

        do_PATCH = do_DELETE = do_HEAD = do_OPTIONS = do_TRACE = do_CONNECT = do_PUT

    return LocalServer((host, port), Handler)
