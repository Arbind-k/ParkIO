"""Local address lookup and point-to-many shortest driving distances."""

from __future__ import annotations

import math
import re
import unicodedata
from collections import defaultdict
from dataclasses import dataclass
from heapq import heappop, heappush


# Local metric projection for spatial indexing and snapping only. Edges use great-circle length.
def project(lat, lon):
    return (lon + 123.16) * 72740, (49.316 - lat) * 111220


def metres(p, q):
    a, b = math.radians(p[0]), math.radians(q[0])
    h = (
        math.sin((a - b) / 2) ** 2
        + math.cos(a) * math.cos(b) * math.sin(math.radians(p[1] - q[1]) / 2) ** 2
    )
    return 12742000 * math.asin(min(1, math.sqrt(h)))


def inside(lat, lon, rings):
    for ring in rings:
        ok = False
        a, b = ring[-1]
        for x, y in ring:
            if (y > lat) != (b > lat) and lon < (a - x) * (lat - y) / (b - y) + x:
                ok = not ok
            a, b = x, y
        if ok:
            return True
    return False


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

    def __init__(self, city, osm, locations):
        self.coverage = city["coverage"]
        self.index = defaultdict(list)
        self.city = city

        def insert(name, y, x, kind):
            if not name:
                return
            key = norm(name)
            if not key:
                return
            candidates = self.index[key]
            if candidates and kind in {"City address", "address"}:
                return
            if (
                candidates
                and kind == "landmark"
                and any(c["source"] in ("City address", "address") for c in candidates)
            ):
                return
            y, x = float(y), float(x)
            if any(
                metres((y, x), (v["latitude"], v["longitude"])) < 42 for v in candidates
            ):
                return
            item = {"label": name, "latitude": y, "longitude": x, "source": kind}
            candidates.append(item)
            if " & " in key:
                self.index[" & ".join(reversed(key.split(" & ")))].append(item)

        for name, y, x in city["addresses"]:
            insert(name, y, x, "City address")
        for name, y, x in city["junctions"]:
            insert(name, y, x, "intersection")
        for name, y, x in osm["addresses"]:
            if inside(y, x, self.coverage):
                insert(name, y, x, "address")
        for rec in locations:
            if rec["kind"] == "street_meter":
                block = rec["address_label"].split("-")[-1]
                if norm(block) not in self.index and re.match(r"^\d+ ", block):
                    insert(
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
                insert(
                    entrance, rec["latitude"], rec["longitude"], "entrance reference"
                )
            name = rec["address_label"].split(" · ")[-1]
            if norm(name) not in self.index and re.match(r"^\d+\s", name):
                insert(name, rec["latitude"], rec["longitude"], "facility address")
        for name, y, x in osm["places"]:
            if inside(y, x, self.coverage):
                insert(name, y, x, "landmark")
        for rec in locations:
            if rec["kind"] != "street_meter" and norm(rec["name"]) not in self.index:
                insert(rec["name"], rec["latitude"], rec["longitude"], "facility")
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
        for k, v in list(self.index.items()):
            if " & " in k:
                no_suffix = re.sub(r" (?:st|ave|dr|blvd|rd|pl|cres|ln)(?= & |$)", "", k)
                if no_suffix != k:
                    self.index[no_suffix].extend(
                        item for item in v if item not in self.index[no_suffix]
                    )
        for special in [
            "Stanley Park",
            "Canada Place",
            "Waterfront Station",
            "Pacific Centre",
        ]:
            key = norm(special)
            if self.index.get(key):
                self.index[key] = self.index[key][:1]
        self.keys = tuple(sorted(self.index))

    def nearby_address(self, lat, lon, street_hint=""):
        # Keep meter references on the named block's street, including the direction.
        wanted = street(street_hint)
        matches = (
            (metres((lat, lon), (y, x)), label)
            for label, y, x in self.city["addresses"]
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
                    res.append(item)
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
            return matches[0]
        if len(matches) > 1:
            raise SearchError("Choose a specific address or map pin.", 409, matches[:8])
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
            length = metres(self.points[a], self.points[b])
            self.lengths.append(length)
            self.names.append(street(name))
            if length < 0.001:
                continue
            if direction & 1:
                self.adj[a].append((b, idx, length))
            if direction & 2:
                self.adj[b].append((a, idx, length))
            if kind in {"motorway", "motorway_link", "trunk", "trunk_link"}:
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

    def snap(self, lat, lon, hint="", max_gap=350):
        x, y = project(lat, lon)
        short = street(hint) if hint else ""
        best = math.inf
        result = None
        cx, cy = math.floor(x / self.CELL), math.floor(y / self.CELL)
        seen = set()
        for ring in range(1, math.ceil(max_gap / self.CELL) + 2):
            for i in range(cx - ring, cx + ring + 1):
                for j in range(cy - ring, cy + ring + 1):
                    if ring > 1 and max(abs(i - cx), abs(j - cy)) < ring:
                        continue
                    for edge in self.grid.get((i, j), ()):
                        if edge in seen:
                            continue
                        seen.add(edge)
                        a, b, _, _, name, kind = self.edges[edge]
                        ax, ay = self.xy[a]
                        bx, by = self.xy[b]
                        dx, dy = bx - ax, by - ay
                        t = max(
                            0.0,
                            min(
                                1.0,
                                ((x - ax) * dx + (y - ay) * dy) / (dx * dx + dy * dy),
                            ),
                        )
                        gap = math.hypot(x - ax - t * dx, y - ay - t * dy)
                        score = (
                            gap
                            + (50 if short and self.names[edge] != short else 0)
                            + (14 if kind == "service" else 0)
                            + (35 if "viaduct" in name.lower() else 0)
                        )
                        if score >= best or gap > max_gap:
                            continue
                        p, q = self.points[a], self.points[b]
                        best = score
                        result = Snap(
                            edge,
                            t,
                            tuple(round(u + (v - u) * t, 7) for u, v in zip(p, q)),
                            gap,
                        )
            if best <= ring * self.CELL:
                break
        return result

    def turn_ok(self, node, prev, edge, other, target):
        old, new = self.edges[edge][3], self.edges[other][3]
        if target == prev and len(self.adj[node]) > 1:
            return False
        only = False
        permitted = False
        for b, kind in self.bans.get((node, old), ()):
            if kind.startswith("only_"):
                only = True
                permitted |= b == new
            elif b == new:
                if kind == "no_u_turn" and target != prev:
                    continue
                if kind == "no_straight_on" and target == prev:
                    continue
                return False
        return permitted or not only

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
            result.append(self.g.points[state[0]])
            state = self.parents[state]
        result.append(self.start.point)
        return result[::-1]
