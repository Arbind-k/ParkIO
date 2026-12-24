"""Challenge each distinct-way no_u_turn with endpoints halfway along its two arcs."""

import gzip
import json
import math
import sys
from pathlib import Path

sys.path.insert(0, str(Path.cwd()))
from backend.geo import Snap
from backend.search import Engine
from reference import Oracle
from spatial import write


def run(out):
    e = Engine()
    g = e.roads
    raw = json.load(gzip.open("backend/assets/roads.json.gz"))
    oracle = Oracle(raw, g.lengths)

    def midpoint(edge):
        a, b = g.edges[edge][:2]
        return Snap(
            edge, 0.5, tuple((u + v) / 2 for u, v in zip(g.points[a], g.points[b])), 0
        )

    results = []
    for n, a, b, kind in raw["turns"]:
        if kind != "no_u_turn" or a == b:
            continue
        for i in oracle.ins[n]:
            for j in oracle.outs[n]:
                incoming = oracle.states[i]
                outgoing = oracle.states[j]
                if incoming[3] != a or outgoing[3] != b:
                    continue
                x, y = midpoint(incoming[2]), midpoint(outgoing[2])
                oracle.solve(x)
                expected = oracle.to(y)
                tree = g.distances(x, 3000)
                route = tree.route(y)
                ok = route is None and expected > 3000
                check = "no in-range path"
                if route:
                    check = oracle.check(tree, y, tree.path(y, route[1]), route)
                    ok = check == "pass" and abs(route[0] - expected) < 1e-6
                results.append(
                    dict(
                        node=n,
                        from_way=a,
                        to_way=b,
                        start_edge=x.edge,
                        end_edge=y.edge,
                        latitude=x.point[0],
                        longitude=x.point[1],
                        end_latitude=y.point[0],
                        end_longitude=y.point[1],
                        parkio_m=route[0] if route else None,
                        reference_m=expected
                        if math.isfinite(expected)
                        else "unreachable",
                        cutoff_m=3000,
                        witness=check,
                        status="PASS" if ok else "FAIL",
                    )
                )
    write(out / "turn_routes.csv", results)
    print(
        "Challenged",
        len(results),
        "different-way turn cases. Failures",
        sum(r["status"] == "FAIL" for r in results),
    )


if __name__ == "__main__":
    run(Path(sys.argv[1]))
