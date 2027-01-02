"""Additional canvas geometry, isolated from the routing graph."""

import math


def map_with_context(engine):
    """Restore bridge spans and nearby approach roads clipped by the city map.

    Both sources use the same projection. The added lines are for drawing
    only. Keep the original land polygon, snap limits and search area intact.
    """
    roads = getattr(engine, "roads", None)
    if roads is None or not hasattr(roads, "xy"):
        return engine.base_map
    spans = {"Lions Gate Bridge", "Burrard Street Bridge", "Granville Bridge",
             "Cambie Street Bridge", "Cambie Street Ramp", "Georgia Viaduct",
             "Dunsmuir Viaduct", "Stanley Park Causeway"}
    lines = {key: [] for key in ("crossing", "approach", "context", "arterial")}
    labels = []
    for a, b, _, _, name, kind in roads.edges:
        x, y = roads.xy[a]
        u, v = roads.xy[b]
        if name in spans:
            group = "approach" if name == "Stanley Park Causeway" else "crossing"
            if name == "Lions Gate Bridge" and abs(v-y) > 400:
                # Use a point on the actual span, close to the park.
                f = .24 if y > v else .76
                angle = (math.degrees(math.atan2(v-y, u-x))+90) % 180-90
                labels.append([round(x+(u-x)*f, 1), round(y+(v-y)*f, 1), round(angle), name, 1])
        else:
            # Only include the neighbouring grid beyond Main St and across
            # False Creek. Exclude driveways and service roads from this layer.
            if max(x, u) < 4190 and max(y, v) < 4250:
                continue
            if kind in ("trunk", "primary", "secondary", "trunk_link", "primary_link", "secondary_link"):
                group = "arterial"
            elif kind in ("residential", "tertiary", "unclassified"):
                group = "context"
            else:
                continue
        lines[group].append(f"M{x:.1f} {y:.1f}L{u:.1f} {v:.1f}")
    return {**engine.base_map, "surroundings": {k: "".join(v) for k, v in lines.items()},
            "labels": labels + engine.base_map["labels"]}
