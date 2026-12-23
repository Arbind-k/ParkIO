"""Rebuild the local car network and searchable OSM names. Requires osmium for this step only."""

import gzip
import json
from collections import Counter, defaultdict
from pathlib import Path
from sys import argv

import osmium

OUT = Path(__file__).resolve().parents[1] / "assets"
# Extra streets outside the service polygon allow routes that leave and re-enter it.
WEST, SOUTH, EAST, NORTH = -123.177, 49.254, -123.076, 49.325
CAR = set(
    "motorway trunk primary secondary tertiary unclassified residential living_street service road".split()
)
CAR |= {k + "_link" for k in ("motorway", "trunk", "primary", "secondary", "tertiary")}
NO = {
    "no",
    "private",
    "agricultural",
    "forestry",
    "military",
    "delivery",
    "emergency",
    "permit",
    "bus",
    "psv",
    "customers",
}
BARRIERS = {
    "block",
    "bollard",
    "cycle_barrier",
    "jersey_barrier",
    "bus_trap",
    "sump_buster",
    "wall",
    "fence",
}


def access(tags):
    return next(
        (
            tags[k]
            for k in ("motorcar", "motor_vehicle", "vehicle", "access")
            if k in tags
        ),
        "",
    )


def inside(x, y):
    return WEST < x < EAST and SOUTH < y < NORTH


class Extract(osmium.SimpleHandler):
    def __init__(self):
        super().__init__()
        self.blocked = set()
        self.coords = {}
        self.ways = {}
        self.turns = []
        self.names = set()
        self.supplement = set()
        self.dropped = Counter()

    def address(self, tags, x, y):
        if not (-123.162 < x < -123.098 and 49.269 < y < 49.317):
            return
        name = tags.get("name", "")
        if name and any(
            k in tags
            for k in (
                "tourism",
                "shop",
                "amenity",
                "railway",
                "leisure",
                "office",
                "building",
                "place",
                "natural",
                "historic",
                "public_transport",
                "aeroway",
            )
        ):
            if tags.get("amenity", "") not in {
                "bench",
                "waste_basket",
                "parking_space",
                "bicycle_parking",
                "drinking_water",
            }:
                self.names.add((name, round(y, 6), round(x, 6)))
        n, s = tags.get("addr:housenumber"), tags.get("addr:street")
        if n and s and n.isdigit():
            self.supplement.add((n + " " + s, round(y, 6), round(x, 6)))

    def node(self, n):
        if not n.location.valid() or not inside(n.location.lon, n.location.lat):
            return
        tags = n.tags
        if access(tags) in NO or (
            tags.get("barrier") in BARRIERS and access(tags) != "yes"
        ):
            self.blocked.add(n.id)
        if "name" in tags or "addr:housenumber" in tags:
            self.address(tags, n.location.lon, n.location.lat)

    def way(self, w):
        h = w.tags.get("highway")
        if (
            not h
            and ("name" in w.tags or "addr:housenumber" in w.tags)
            and w.is_closed()
            and len(w.nodes) > 2
        ):
            p = w.nodes[0].location
            if p.valid() and inside(p.lon, p.lat):
                points = [(n.lon, n.lat) for n in w.nodes if n.location.valid()]
                self.address(
                    w.tags,
                    sum(x for x, y in points) / len(points),
                    sum(y for x, y in points) / len(points),
                )
        if h not in CAR or w.tags.get("area") == "yes" or access(w.tags) in NO:
            return
        if w.tags.get("service") in {
            "driveway",
            "drive-through",
            "parking_aisle",
            "emergency_access",
        }:
            return
        if (
            w.tags.get("indoor") == "yes"
            or w.tags.get("proposed") == "yes"
            or w.tags.get("construction") == "yes"
        ):
            return
        oneway = w.tags.get(
            "oneway:motorcar",
            w.tags.get("oneway:motor_vehicle", w.tags.get("oneway", "")),
        )
        if not oneway and (
            w.tags.get("junction") in {"roundabout", "circular"}
            or h in ("motorway", "motorway_link")
        ):
            oneway = "yes"
        forward = (
            oneway not in ("-1", "reverse")
            and w.tags.get("motor_vehicle:forward", "") not in NO
        )
        back = (
            oneway not in ("1", "yes", "true")
            and w.tags.get("motor_vehicle:backward", "") not in NO
        )
        if not (back or forward):
            return
        prev = None
        for n in w.nodes:
            if (
                n.ref in self.blocked
                or not n.location.valid()
                or not inside(n.lon, n.lat)
            ):
                prev = None
                continue
            if prev and prev[0] != n.ref:
                self.coords[prev[0]] = prev[1]
                self.coords[n.ref] = (round(n.lat, 7), round(n.lon, 7))
                # A separate destination flag prevents alley shortcuts through restricted sites.
                row = self.ways.setdefault(
                    w.id,
                    [w.tags.get("name", ""), h, access(w.tags) == "destination", []],
                )
                row[3].append((prev[0], n.ref, forward, back))
            prev = (n.ref, (round(n.lat, 7), round(n.lon, 7)))

    def relation(self, r):
        if not r.tags.get("type", "").startswith("restriction"):
            return
        kind = r.tags.get(
            "restriction:motorcar",
            r.tags.get("restriction:motor_vehicle", r.tags.get("restriction", "")),
        )
        if not (kind.startswith("no_") or kind.startswith("only_")) or set(
            r.tags.get("except", "").split(";")
        ) & {"motorcar", "motor_vehicle", "vehicle"}:
            return
        fs = [m.ref for m in r.members if m.role == "from" and m.ref in self.ways]
        ts = [m.ref for m in r.members if m.role == "to" and m.ref in self.ways]
        if not fs or not ts:
            return
        via = [m.ref for m in r.members if m.role == "via" and m.type == "n"]
        if len(via) != 1:
            self.dropped["via_way"] += 1
            return
        for a in fs:
            for b in ts:
                self.turns.append((via[0], a, b, kind))

    def write(self, path):
        adj = defaultdict(list)
        rev = defaultdict(list)
        for _, _, dest, pairs in self.ways.values():
            if dest:
                continue
            for a, b, f, r in pairs:
                if f:
                    adj[a].append(b)
                    rev[b].append(a)
                if r:
                    adj[b].append(a)
                    rev[a].append(b)

        def visit(graph, start):
            seen = {start}
            todo = [start]
            while todo:
                for v in graph[todo.pop()]:
                    if v not in seen:
                        seen.add(v)
                        todo.append(v)
            return seen

        def near(n):
            y, x = self.coords[n]
            return abs(y - 49.2825) + abs(x + 123.119)

        centre = min(adj, key=near)
        connected = visit(adj, centre) & visit(rev, centre)
        nodes = {n: i for i, n in enumerate(sorted(connected))}
        edges = []
        for way, (name, kind, dest, pairs) in self.ways.items():
            # Use unrestricted public roads. Omit destination-only private access shortcuts.
            if dest:
                continue
            for a, b, f, r in pairs:
                if a in nodes and b in nodes:
                    edges.append(
                        [nodes[a], nodes[b], int(f) + 2 * int(r), way, name, kind]
                    )
        turns = [(nodes[v], a, b, k) for v, a, b, k in self.turns if v in nodes]
        print(
            "nodes, segments, restrictions, skipped, POIs, addresses",
            len(nodes),
            len(edges),
            len(turns),
            self.dropped,
            len(self.names),
            len(self.supplement),
        )
        stamp = osmium.io.Reader(path).header().get("osmosis_replication_timestamp")
        doc = dict(
            as_of=stamp,
            credit="© OpenStreetMap contributors, ODbL 1.0",
            nodes=[self.coords[n] for n in nodes],
            edges=edges,
            turns=turns,
            places=sorted(self.names),
            addresses=sorted(self.supplement),
        )
        (OUT / "roads.json.gz").write_bytes(
            gzip.compress(
                json.dumps(doc, separators=(",", ":"), ensure_ascii=False).encode(),
                mtime=0,
            )
        )


if __name__ == "__main__":
    extract = Extract()
    extract.apply_file(argv[1], locations=True)
    extract.write(argv[1])
