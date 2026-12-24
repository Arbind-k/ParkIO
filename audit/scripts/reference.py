"""Independent transition graph and unpruned SciPy solver, without importing ParkIO."""

import math
from collections import defaultdict

import numpy as np
from pyproj import Geod
from scipy.sparse import csr_matrix
from scipy.sparse.csgraph import dijkstra

WGS = Geod(ellps="WGS84")


def distance(p, q):
    return WGS.inv(p[1], p[0], q[1], q[0])[2]


class Oracle:
    """A state is a completed oriented segment. Precompute ALL legal transitions."""

    def __init__(self, raw, weights):
        self.edges = raw["edges"]
        self.lengths = weights
        self.points = raw["nodes"]
        self.ins, self.outs = defaultdict(list), defaultdict(list)
        self.states = []
        self.lookup = {}
        rules = defaultdict(list)
        for via, before, after, tag in raw["turns"]:
            if not tag.endswith("_on_red"):
                rules[via, before].append((after, tag))
        for e, (a, b, mask, way, *_) in enumerate(self.edges):
            if weights[e] < 0.001:
                continue
            for flag, i, j in [(1, a, b), (2, b, a)]:
                if mask & flag:
                    k = len(self.states)
                    self.states.append((i, j, e, way))
                    self.ins[j].append(k)
                    self.outs[i].append(k)
                    self.lookup[(j, e)] = k
        self.allowed = [set() for _ in self.states]
        self.before = [[] for _ in self.states]
        for k, (src, n, e, way) in enumerate(self.states):
            rules_here = rules[n, way]
            for nxt in self.outs[n]:
                _, dst, f, target = self.states[nxt]
                reverse = dst == src

                def applies(to, tag):
                    if to != target:
                        return False
                    if to == way and tag.endswith("u_turn"):
                        return reverse
                    if to == way and tag.endswith("straight_on"):
                        return not reverse
                    return True

                required = [
                    applies(to, t) for to, t in rules_here if t.startswith("only_")
                ]
                forbidden = any(
                    applies(to, t) for to, t in rules_here if t.startswith("no_")
                )
                if forbidden or required and not any(required):
                    continue
                if (
                    reverse
                    and len(self.outs[n]) > 1
                    and not any(
                        t == "only_u_turn" and applies(to, t) for to, t in rules_here
                    )
                ):
                    continue
                self.allowed[k].add(nxt)
                self.before[nxt].append(k)
        rows, cols, data = [], [], []
        for arc, followers in enumerate(self.allowed):
            for other in followers:
                rows.append(arc)
                cols.append(other)
                data.append(weights[self.states[other][2]])
        size = len(self.states)
        self.matrix = csr_matrix((data, (rows, cols)), shape=(size, size))

    def compare_turns(self, g):
        for k, (src, n, e, way) in enumerate(self.states):
            for nxt in self.outs[n]:
                _, dst, f, target = self.states[nxt]
                observed = g.turn_ok(n, src, e, f, dst)
                if observed != (nxt in self.allowed[k]):
                    yield dict(
                        via=n,
                        from_edge=e,
                        to_edge=f,
                        from_way=way,
                        to_way=target,
                        app_permits=observed,
                        reference_permits=not observed,
                    )

    def solve(self, start):
        self.start = start
        e = start.edge
        a, b, d, *_ = self.edges[e]
        self.vertex = a if start.t == 0 else b if start.t == 1 else None
        self.first = {}
        if self.vertex is not None:
            for i in self.outs[self.vertex]:
                self.first[i] = self.lengths[self.states[i][2]]
        else:
            for flag, node, frac in [(1, b, 1 - start.t), (2, a, start.t)]:
                if flag & d:
                    self.first[self.lookup[node, e]] = frac * self.lengths[e]
        # Multi-source via independent full distance rows plus the partial first arc.
        self.dist = np.full(len(self.states), np.inf)
        for index, cost in self.first.items():
            self.dist = np.minimum(
                self.dist, dijkstra(self.matrix, indices=index, directed=True) + cost
            )
        return self

    def to(self, end):
        e = end.edge
        a, b, d, *_ = self.edges[e]
        if end.t in (0, 1):
            dst = a if not end.t else b
            if dst == self.vertex:
                return 0.0
            return min((self.dist[i] for i in self.ins[dst]), default=math.inf)
        options = []
        if e == self.start.edge:
            t = end.t - self.start.t
            if not t or (t > 0 and d & 1) or (t < 0 and d & 2):
                options.append(abs(t) * self.lengths[e])
        for flag, src, dst, fraction in [(1, a, b, end.t), (2, b, a, 1 - end.t)]:
            if not d & flag:
                continue
            arc = self.lookup[dst, e]
            cost = (
                0
                if src == self.vertex
                else min((self.dist[k] for k in self.before[arc]), default=math.inf)
            )
            options.append(cost + fraction * self.lengths[e])
        return min(options, default=math.inf)

    def check(self, tree, end, path, route):
        """Decode the proposed witness and independently check every node, turn and cost."""
        cost, state = route
        start = self.start
        if tuple(path[0]) != tuple(start.point) or tuple(path[-1]) != tuple(end.point):
            return "endpoints"
        if state is None:
            d = self.edges[end.edge][2]
            delta = end.t - start.t
            if (
                len(path) != 2
                or start.edge != end.edge
                or not ((delta >= 0 and d & 1) or (delta <= 0 and d & 2))
            ):
                return "same edge direction"
            return (
                "pass"
                if abs(abs(delta) * self.lengths[end.edge] - cost) < 1e-6
                else "same edge cost"
            )
        witness = []
        while state is not None:
            witness.append(state)
            state = tree.parents[state]
            if len(witness) > len(self.states) + 1:
                return "cycle"
        witness.reverse()
        if [tuple(p) for p in path[1:-1]] != [
            tuple(self.points[n]) for n, e in witness
        ]:
            return "polyline interior"
        prev = None
        last = self.vertex
        total = 0.0
        for i, (n, e) in enumerate(witness):
            if e == -1:
                if i or n != self.vertex:
                    return "wrong root"
                continue
            idx = self.lookup.get((n, e))
            if idx is None:
                return "direction"
            if (
                i == 0
                and self.vertex is not None
                and n == self.vertex
                and e == start.edge
            ):
                continue
            if prev is None:
                if idx not in self.first:
                    return "first segment"
                total += self.first[idx]
            else:
                if idx not in self.allowed[prev]:
                    return "turn or gap"
                total += self.lengths[e]
            prev, last = idx, n
        a, b = self.edges[end.edge][:2]
        if last not in (a, b):
            return "final gap"
        frac = end.t if last == a else 1 - end.t
        if frac:
            arc = self.lookup.get((b if last == a else a, end.edge))
            if arc is None or prev is not None and arc not in self.allowed[prev]:
                return "last turn"
            total += frac * self.lengths[end.edge]
        return "pass" if abs(total - cost) < 1e-6 else "sum"
