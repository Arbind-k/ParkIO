"""Local address lookup and point-to-many shortest driving distances."""

from __future__ import annotations

import math
import re
import unicodedata
from collections import defaultdict
from dataclasses import dataclass
from heapq import heappop, heappush
from itertools import combinations

# Frozen affine transform shared by city.json.gz, the canvas and its inverse.
# Changing this requires rebuilding the map. Do not use it as an odometer.
MAP_WEST, MAP_NORTH = -123.16, 49.316
MAP_X, MAP_Y = 72740.0, 111220.0
WGS84_A, WGS84_F = 6378137.0, 1 / 298.257223563
WGS84_E2 = WGS84_F * (2 - WGS84_F)


def project(lat: float, lon: float) -> tuple[float, float]:
    return (lon - MAP_WEST) * MAP_X, (MAP_NORTH - lat) * MAP_Y


def scales(lat: float) -> tuple[float, float]:
    """East and north metres per degree from the WGS84 radii of curvature."""
    phi = math.radians(lat)
    q = 1 - WGS84_E2 * math.sin(phi) ** 2
    normal = WGS84_A / math.sqrt(q)
    return (
        math.radians(normal * math.cos(phi)),
        math.radians(normal * (1 - WGS84_E2) / q),
    )


def metres(p, q) -> float:
    """Short local WGS84 separation in Vancouver, using the midpoint tangent plane."""
    east, north = scales((p[0] + q[0]) / 2)
    return math.hypot((p[1] - q[1]) * east, (p[0] - q[0]) * north)


def _segments(ring):
    return zip(ring, ring[-1:] + ring[:-1])


def _interior(lat, lon, segments):
    """Ray parity with a strict boundary. Points on the edge are outside."""
    ok = False
    for (x, y), (a, b) in segments:
        if not (y <= lat <= b or b <= lat <= y):
            continue
        if min(a, x) <= lon <= max(a, x) and abs(
            (lon - x) * (b - y) - (lat - y) * (a - x)
        ) <= 1e-13 * math.hypot(b - y, a - x):
            return False
        if (y > lat) != (b > lat) and lon < (a - x) * (lat - y) / (b - y) + x:
            ok = not ok
    return ok


def inside(lat, lon, rings):
    """Strict interior of a union of exterior longitude/latitude rings."""
    return any(_interior(lat, lon, _segments(ring)) for ring in rings if len(ring) >= 3)


class Coverage:
    """Index every polygon segment in every 0.001-degree latitude band it touches."""

    BANDS_PER_DEGREE = 1000

    def __init__(self, rings):
        self.bands = defaultdict(lambda: defaultdict(list))
        for i, ring in enumerate(rings):
            if len(ring) < 3:
                continue
            for edge in _segments(ring):
                low, high = sorted(
                    math.floor(y * self.BANDS_PER_DEGREE) for _, y in edge
                )
                for j in range(low, high + 1):
                    self.bands[j][i].append(edge)

    def contains(self, lat, lon):
        rings = self.bands.get(math.floor(lat * self.BANDS_PER_DEGREE), {})
        return any(_interior(lat, lon, edges) for edges in rings.values())


WORDS = {
    "street": "st",
    "avenue": "ave",
    "av": "ave",
    "boulevard": "blvd",
    "drive": "dr",
    "road": "rd",
    "crescent": "cres",
    "place": "pl",
    "lane": "ln",
    "centre": "center",
    "west": "w",
    "east": "e",
    "south": "s",
    "north": "n",
    "and": "&",
    "at": "&",
}


def norm(text):
    s = (
        unicodedata.normalize("NFKD", text.casefold())
        .encode("ascii", "ignore")
        .decode()
    )
    s = re.sub(r"\s+[a-z]\d[a-z]\s?\d[a-z]\d\b", " ", s)
    s = re.sub(r"^\s*(?:unit\s*)?\d+\s*-\s*(?=\d+\s)", "", s)
    s = re.sub(r"[, ]+vancouver\b.*$|,?\s+(?:bc|british columbia|canada)$", "", s)
    return " ".join(
        WORDS.get(tok, tok)
        for tok in re.findall(r"[a-z0-9]+|&", s.replace("@", "&").replace("'", ""))
    )


def street(text):
    return re.sub(r"^\d+ ", "", norm(re.sub(r"^\d+-", "", text)))


class SearchError(ValueError):
    def __init__(self, message, status=400, choices=None):
        super().__init__(message)
        self.status = status
        self.choices = choices or []


class Places:
    """Use local civic records first. Never silently pick a distant fuzzy match."""

    CLUSTER_M = 42
    AMBIGUOUS_CIVIC_M = 150

    def __init__(self, city, osm, locations):
        self.coverage = city["coverage"]
        self.boundary = Coverage(self.coverage)
        self.index = defaultdict(list)
        self.city = city
        self.address_grid = defaultdict(list)
        self._index_civic_points(city["addresses"])
        # Precedence is significant. Civic addresses win over entrances and venues.
        self._index_addresses(city, osm)
        self._index_parking(locations)
        self._index_venues(osm, locations)
        self._add_aliases()
        self._add_intersections()
        self._prefer_primary_points()
        self.keys = tuple(sorted(self.index))

    def _index_civic_points(self, addresses):
        by_address = defaultdict(list)
        for addr in addresses:
            self.address_grid[self._block(*addr[1:])].append(addr)
            by_address[norm(addr[0])].append(addr[1:])
        self.spreads = {
            key: max(metres(a, b) for a, b in combinations(points, 2))
            for key, points in by_address.items()
            if len(points) > 1
        }

    def _insert(self, name, y, x, kind):
        if not name:
            return
        key = norm(name)
        if not key:
            return
        candidates = self.index[key]
        if candidates and (
            kind == "address"
            or (
                kind == "City address"
                and self.spreads.get(key, 0) <= self.AMBIGUOUS_CIVIC_M
            )
        ):
            return
        if (
            candidates
            and kind == "landmark"
            and any(c["source"] in ("City address", "address") for c in candidates)
        ):
            return
        y, x = float(y), float(x)
        if any(
            metres((y, x), (v["latitude"], v["longitude"])) < self.CLUSTER_M
            for v in candidates
        ):
            return
        item = {"label": name, "latitude": y, "longitude": x, "source": kind}
        if kind == "City address" and self.spreads.get(key, 0) > self.CLUSTER_M:
            item["address_spread_m"] = round(self.spreads[key], 2)
        candidates.append(item)
        if " & " in key:
            self.index[" & ".join(reversed(key.split(" & ")))].append(item)

    def _index_addresses(self, city, osm):
        for name, y, x in city["addresses"]:
            self._insert(name, y, x, "City address")
        for name, y, x in city["junctions"]:
            self._insert(name, y, x, "intersection")
        for name, y, x in osm["addresses"]:
            if self.boundary.contains(y, x):
                self._insert(name, y, x, "address")

    def _index_parking(self, locations):
        for rec in locations:
            if rec["kind"] == "street_meter":
                block = rec["address_label"].split("-")[-1]
                if norm(block) not in self.index and re.match(r"^\d+ ", block):
                    self._insert(
                        block.title(),
                        rec["latitude"],
                        rec["longitude"],
                        "meter block, approximate",
                    )
                continue
            entrance = rec["entrance"]
            if (
                re.fullmatch(r"\d+ [a-zA-Z .]+", entrance)
                and norm(entrance) not in self.index
            ):
                self._insert(
                    entrance, rec["latitude"], rec["longitude"], "entrance reference"
                )
            name = rec["address_label"].split(" · ")[-1]
            if norm(name) not in self.index and re.match(r"^\d+\s", name):
                self._insert(name, rec["latitude"], rec["longitude"], "facility address")

    def _index_venues(self, osm, locations):
        for name, y, x in osm["places"]:
            if self.boundary.contains(y, x):
                self._insert(name, y, x, "landmark")
        for rec in locations:
            if rec["kind"] != "street_meter" and norm(rec["name"]) not in self.index:
                self._insert(rec["name"], rec["latitude"], rec["longitude"], "facility")

    def _add_aliases(self):
        # Name aliases resolve to existing points in the data.
        for alias, target in [
            ("English Bay", "English Bay Beach"),
            ("Vancouver Public Library", "350 W Georgia St"),
            ("VPL", "350 W Georgia St"),
            ("Central Library", "350 W Georgia St"),
            ("Canada Place Cruise Ship Terminal", "999 Canada Place"),
            ("Main Street Science World Station", "Main Street–Science World"),
            ("Pacific Centre", "701 W Georgia St"),
            ("CF Pacific Centre", "701 W Georgia St"),
            ("Canada Place", "999 Canada Place"),
            ("Waterfront Station", "601 W Cordova St"),
            ("International Village Mall", "88 W Pender St"),
            ("The Post", "658 Homer St"),
        ]:
            matches = self.index.get(norm(target))
            if matches:
                self.index[norm(alias)] = [
                    dict(matches[0], label=alias + " · " + target)
                ]
        # In this Vancouver-only index use the venue's actual name and point.
        for alias, venue in (("Rogers Stadium", "Rogers Arena"),
                             ("BC Place Stadium", "BC Place"),
                             ("Orpheum Theatre", "Orpheum"),
                             ("B.C. Place", "BC Place")):
            matches = self.index.get(norm(venue))
            if matches and not self.index.get(norm(alias)):
                self.index[norm(alias)] = list(matches)
        for name in ("Granville", "Burrard", "Vancouver City Centre"):
            matches = self.index.get(norm(name))
            if matches:
                self.index[norm(name + " Station")] = [
                    dict(m, label=name + " Station") for m in matches
                ]
        wings = [
            self.index.get(norm("Vancouver Convention Centre " + wing), [])
            for wing in ("East", "West")
        ]
        if all(wings):
            self.index[norm("Vancouver Convention Centre")] = [
                m for wing in wings for m in wing
            ]

    def _add_intersections(self):
        for k, v in list(self.index.items()):
            if " & " in k:
                no_suffix = re.sub(r" (?:st|ave|dr|blvd|rd|pl|cres|ln)(?= & |$)", "", k)
                if no_suffix != k:
                    self.index[no_suffix].extend(
                        item for item in v if item not in self.index[no_suffix]
                    )

    def _prefer_primary_points(self):
        for special in [
            "Stanley Park",
            "Canada Place",
            "Waterfront Station",
            "Pacific Centre",
        ]:
            key = norm(special)
            if self.index.get(key):
                self.index[key] = self.index[key][:1]

    @staticmethod
    def _block(lat, lon):
        # At these latitudes both dimensions span more than 100 m.
        return math.floor(lat * 500), math.floor(lon * 500)

    def nearby_address(self, lat, lon, street_hint=""):
        i, j = self._block(lat, lon)
        # Keep meter references on the named block's street, including the direction.
        wanted = street(street_hint)
        matches = (
            (metres((lat, lon), (y, x)), label)
            for a in range(i - 1, i + 2)
            for b in range(j - 1, j + 2)
            for label, y, x in self.address_grid.get((a, b), ())
            if abs(y - lat) < 0.001
            and abs(x - lon) < 0.0015
            and (not wanted or street(label) == wanted)
        )
        gap, label = min(matches, default=(math.inf, None))
        return label if gap <= 100 else None

    def suggest(self, text, limit=7):
        q = norm(text)
        if not q:
            return []
        tokens = q.split()
        entries = []
        for key in self.keys:
            if key == q:
                weight = 0
            elif key.startswith(q):
                weight = 1
            elif q in key:
                weight = 2
            elif len(tokens) > 1 and all(w in key.split() for w in tokens):
                weight = 3
            else:
                continue
            entries.append((weight, len(key), key))
        res = []
        for _, _, k in sorted(entries):
            for item in self.index[k]:
                if item not in res:
                    res.append(item.copy())
                if len(res) == limit:
                    return res
        return res

    def resolve(self, text):
        q = norm(text)
        matches = self.index.get(q, [])
        if not matches and q:
            # A house number plus street name may omit the suffix. Never guess the number.
            matches = [
                p
                for k in self.keys
                if k.startswith(q + " ")
                and k[len(q) + 1 :]
                in {"st", "ave", "dr", "pl", "blvd", "rd", "ln", "cres"}
                for p in self.index[k]
            ]
        if len(matches) == 1:
            return matches[0].copy()
        if len(matches) > 1:
            raise SearchError("Choose a specific address or map pin.", 409, [p.copy() for p in matches[:8]])
        raise SearchError(
            "Address not found in the downtown area. Try a suggestion or drop a pin.",
            404,
            self.suggest(text),
        )


@dataclass(frozen=True)
class Snap:
    edge: int
    t: float
    point: tuple
    gap: float


class RoadNetwork:
    """Directed car graph. Each search runs one Dijkstra for all destinations.

    Incoming directed arc is part of the state, so a turn ban applies only
    on the correct approach. Snap to line interiors, never to arbitrary nodes.
    """

    CELL = 120
    SNAP_LIMIT_M = 80
    STREET_MISMATCH_M = 50
    SERVICE_PENALTY_M = 14
    VIADUCT_PENALTY_M = 35
    EXCLUDED = frozenset({"motorway", "motorway_link", "trunk", "trunk_link"})
    # The downtown portion of Seymour serves signed parking entrances. In
    # this extract it is tagged trunk. Only a matching street can use it.
    NAMED_FRONTAGES = frozenset({"seymour st"})

    def __init__(self, data):
        self.points = data["nodes"]
        self.xy = [project(*p) for p in self.points]
        self.edges = data["edges"]
        self.lengths = []
        self.grid = defaultdict(list)
        self.adj = [[] for n in self.points]
        self.names = []
        self.bans = defaultdict(list)
        for n, a, b, k in data["turns"]:
            if not k.endswith("_on_red"):
                self.bans[n, a].append((b, k))
        for idx, (a, b, direction, way, name, kind) in enumerate(self.edges):
            if not (
                0 <= a < len(self.points)
                and 0 <= b < len(self.points)
                and direction in (1, 2, 3)
            ):
                raise ValueError(f"Invalid segment {idx}")
            length = metres(self.points[a], self.points[b])
            if not math.isfinite(length):
                raise ValueError(f"Invalid coordinates on segment {idx}")
            self.lengths.append(length)
            self.names.append(street(name))
            if length < 0.001:
                continue
            if direction & 1:
                self.adj[a].append((b, idx, length))
            if direction & 2:
                self.adj[b].append((a, idx, length))
            if kind in self.EXCLUDED and not (
                kind == "trunk" and self.names[idx] in self.NAMED_FRONTAGES
            ):
                continue
            (x, y), (u, v) = self.xy[a], self.xy[b]
            for i in range(
                math.floor(min(x, u) / self.CELL), math.floor(max(x, u) / self.CELL) + 1
            ):
                for j in range(
                    math.floor(min(y, v) / self.CELL),
                    math.floor(max(y, v) / self.CELL) + 1,
                ):
                    self.grid[i, j].append(idx)

    def snap(
        self, lat, lon, hint="", max_gap=150, *, require_street=False
    ) -> Snap | None:
        """Find the minimum penalized score inside a hard, unpenalized gap.

        The grid uses canvas coordinates. Query a bounding box in the query's
        own metric, then project onto each segment in that metric. A candidate
        within the limit must intersect this box. No score-based early exit.
        """
        x, y = project(lat, lon)
        east, north = scales(lat)
        sx, sy = east / MAP_X, north / MAP_Y
        short = street(hint) if hint else ""

        def cells(pos, scale):
            reach = max_gap / scale
            return range(
                math.floor((pos - reach) / self.CELL),
                math.floor((pos + reach) / self.CELL) + 1,
            )

        candidates = set()
        for i in cells(x, sx):
            for j in cells(y, sy):
                candidates.update(self.grid.get((i, j), ()))
        best = (math.inf, math.inf)
        result = None
        for edge in candidates:
            a, b, _, _, name, kind = self.edges[edge]
            if (require_street or kind in self.EXCLUDED) and (
                not short or short != self.names[edge]
            ):
                continue
            p, q = self.points[a], self.points[b]
            dx, dy = (q[1] - p[1]) * east, (q[0] - p[0]) * north
            u, v = (lon - p[1]) * east, (lat - p[0]) * north
            t = max(0.0, min(1.0, (u * dx + v * dy) / (dx * dx + dy * dy)))
            gap = math.hypot(u - t * dx, v - t * dy)
            if gap > max_gap:
                continue
            score = gap
            if short and self.names[edge] != short:
                score += self.STREET_MISMATCH_M
            if kind == "service":
                score += self.SERVICE_PENALTY_M
            if "viaduct" in name.lower():
                score += self.VIADUCT_PENALTY_M
            if (score, edge) < best:
                best = score, edge
                point = tuple(j + (k - j) * t for j, k in zip(p, q))
                result = Snap(edge, t, point, metres((lat, lon), point))
        return result

    def turn_ok(self, node, prev, edge, other, target):
        """Match restrictions by way pair. Same-way reversals need direction too."""
        old, new = self.edges[edge][3], self.edges[other][3]
        reverse = target == prev
        only = permitted = mandated_reversal = False
        for to, kind in self.bans.get((node, old), ()):
            match = to == new
            # A divided road may have distinct ways and distinct far nodes.
            if old == to:
                if kind.endswith("u_turn"):
                    match &= reverse
                elif kind.endswith("straight_on"):
                    match &= not reverse
            if kind.startswith("only_"):
                only = True
                permitted |= match
                mandated_reversal |= match and kind == "only_u_turn"
            elif match:
                return False
        if reverse and len(self.adj[node]) > 1 and not mandated_reversal:
            return False
        return not only or permitted

    def distances(self, start, radius):
        return Drive(self, start, radius)


class Drive:
    """Distances to directed road segments, including partial first and last edges."""

    def __init__(self, g, start, radius):
        self.g = g
        self.start = start
        self.radius = radius
        costs = {}
        heap = []
        self.approaches = {}
        self.parents = {}

        def push(node, edge, d, prev):
            key = node, edge
            if d <= radius and d < costs.get(key, math.inf):
                costs[key] = d
                self.parents[key] = prev
                heappush(heap, (d, node, edge))

        a, b, dirs, *_ = g.edges[start.edge]
        if dirs & 1:
            push(b, start.edge, (1 - start.t) * g.lengths[start.edge], None)
        if dirs & 2:
            push(a, start.edge, start.t * g.lengths[start.edge], None)
        if start.t in (0.0, 1.0):
            push(a if start.t == 0 else b, -1, 0.0, None)
        while heap:
            d, node, edge = heappop(heap)
            if d != costs[node, edge]:
                continue
            p, q = g.edges[edge][:2] if edge != -1 else (-1, -1)
            prev = p if node == q else q
            for target, other, length in g.adj[node]:
                # The heap settles incoming states in distance order. The first
                # LEGAL approach minimizes cost for this outgoing arc. Beyond
                # it, via-node restrictions cannot depend on earlier history.
                if (node, other) in self.approaches:
                    continue
                if edge != -1 and not g.turn_ok(node, prev, edge, other, target):
                    continue
                self.approaches[node, other] = (d, (node, edge))
                push(target, other, d + length, (node, edge))
        self.costs = costs
        self.nodes = {}
        for key, value in costs.items():
            if value < self.nodes.get(key[0], (math.inf, None))[0]:
                self.nodes[key[0]] = value, key

    def route(self, end):
        if not end:
            return None
        e = end.edge
        a, b, dirs, *_ = self.g.edges[e]
        length = self.g.lengths[e]
        best = math.inf
        at = None
        if e == self.start.edge:
            dt = end.t - self.start.t
            if (dt >= 0 and dirs & 1) or (dt <= 0 and dirs & 2):
                best = abs(dt) * length
        for n, part in ((a, end.t), (b, 1 - end.t)):
            pair = self.approaches.get((n, e)) if part else self.nodes.get(n)
            if pair and pair[0] + length * part < best:
                best = pair[0] + length * part
                at = pair[1]
        if best > self.radius:
            return None
        return best, at

    def path(self, end, state):
        result = [end.point]
        while state is not None:
            result.append(self.g.points[state[0]][:])
            state = self.parents[state]
        result.append(self.start.point)
        return result[::-1]
