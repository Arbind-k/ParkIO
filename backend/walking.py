"""Offline walking estimates using the connected public street centrelines.

This extract has vehicle directions but no accurate pedestrian permissions.
Use the network for comparisons only. Offer a separate directions link for
actual pedestrian navigation. Never substitute a car or crow-flight length.
"""

from __future__ import annotations

import math
from functools import lru_cache
from heapq import heappop, heappush
from urllib.parse import urlencode

from .geo import RoadNetwork
from .integrity import coordinates

PACE_M_PER_MINUTE = 80
STREETS = frozenset({
    "residential", "living_street", "unclassified", "tertiary", "secondary",
    "primary", "pedestrian", "footway", "service",
})


def walking_url(parking, pin):
    def latlon(p):
        return f"{p[0]:.7f},{p[1]:.7f}"

    return "https://www.google.com/maps/dir/?" + urlencode({
        "api": 1, "origin": latlon(parking), "destination": latlon(pin),
        "travelmode": "walking",
    })


class WalkNetwork:
    """Use the same nodes, preserving grade separation and partial segments."""

    def __init__(self, roads):
        # Restrict both snapping AND routing. Never use ramps or viaducts
        # as shortcuts, even if an otherwise good route passes near one.
        edges = [
            (a, b, 3, way, name, kind)
            for a, b, _, way, name, kind in roads.edges
            if kind in STREETS and "viaduct" not in name.lower()
            and "tunnel" not in name.lower()
        ]
        self.graph = RoadNetwork({"nodes": roads.points, "edges": edges, "turns": []})
        # Parking points repeat between searches. Only cache their street
        # matches, never a route from a previous destination.
        self.match = lru_cache(maxsize=4096)(
            lambda p: self.graph.snap(*p, max_gap=100)
        )

    def to(self, pin, limit=math.inf, label=""):
        return Walks(self, pin, limit, label)


# The two venue pins refer to building centres. Consider streets on different
# sides, without claiming that any point is a particular public gate. A pin
# placed by the user at an entrance always uses its own nearest street.
FRONTAGES = {
    "BC Place": ("Expo Boulevard", "Pacific Boulevard"),
    "Rogers Arena": ("Expo Boulevard", "Griffiths Way", "Pat Quinn Way", "Pacific Boulevard"),
}


class Walks:
    """A single multi-source Dijkstra search, rooted at the destination.

    A street can be walked in either direction in this approximation. This
    needs just one state per node and ignores turn bans for motor vehicles.
    """

    def __init__(self, network, pin, limit, label):
        self.pin = tuple(pin)
        self.match = network.match
        self.limit = limit
        self.g = g = network.graph
        self.routes = {}
        self.parents = {}
        self.costs = {}
        self.ends = {}
        heap = []

        def push(node, cost, parent):
            if cost <= limit and cost < self.costs.get(node, math.inf):
                self.costs[node] = cost
                self.parents[node] = parent
                heappush(heap, (cost, node))

        for name in ("", *FRONTAGES.get(label, ())):
            end = g.snap(*pin, name, max_gap=150, require_street=bool(name))
            if end is None or end.edge in self.ends:
                continue
            self.ends[end.edge] = end
            for node, partial in self.sides(end):
                push(node, partial + end.gap, end)

        while heap:
            distance, node = heappop(heap)
            if distance != self.costs[node]:
                continue
            for target, _, length in g.adj[node]:
                push(target, distance + length, node)

    def sides(self, point):
        a, b = self.g.edges[point.edge][:2]
        length = self.g.lengths[point.edge]
        return ((a, point.t * length), (b, (1 - point.t) * length))

    def measure(self, parking):
        p = tuple(parking)
        if p == self.pin:
            return 0.0
        if p in self.routes:
            return self.routes[p][0]
        start = self.match(p)
        if not start or not self.ends:
            return None
        best, first = math.inf, None
        end = self.ends.get(start.edge)
        if end:
            # Same segment, so no detour to the nearest intersection.
            best = abs(start.t - end.t) * self.g.lengths[start.edge] + end.gap
            first = end
        for node, partial in self.sides(start):
            cost = partial + self.costs.get(node, math.inf)
            if cost < best:
                best, first = cost, node
        total = start.gap + best
        if first is None or total > self.limit:
            return None
        self.routes[p] = total, start, first
        return total

    def path(self, p):
        if p == self.pin:
            return [p, p]
        _, start, node = self.routes[p]
        result = [start.point]
        while isinstance(node, int):
            result.append(self.g.points[node])
            node = self.parents[node]
        result.append(node.point)
        return result

    def describe(self, row, with_path=True):
        p = tuple(coordinates(row))
        result = {"directions_url": walking_url(p, self.pin)}
        total = self.measure(p)
        if total is None:
            result["basis"] = "unavailable"
            return result
        result.update(
            basis="street_estimate", minutes=math.ceil(total / PACE_M_PER_MINUTE),
            metres=total,
        )
        if with_path:
            # Street points are ordered from parking to the destination.
            # The map draws the two estimated access gaps separately.
            result["path"] = self.path(p)
        return result
