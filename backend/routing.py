"""Resolve a destination once and keep all per-search route state together."""

from __future__ import annotations

import math
from dataclasses import dataclass
from functools import lru_cache

from .geo import Drive, SearchError, Snap, metres, norm
from .integrity import coordinates
from .request import MAX_KM, SearchRequest, check_number
from .walking import Walks

ORIGIN_LIMIT_M = 150
PARK_LANDMARK_LIMIT_M = 250


@dataclass(frozen=True)
class Routes:
    origin: dict
    start: Snap
    road: str
    pin: tuple[float, float]
    radius_m: float
    direct: bool
    by_walk: bool
    drive: Drive
    walks: Walks | None
    driver: Drive | None

    def route_for(self, snap, point):
        """A short venue radius can include a much longer one-way drive."""
        if self.direct and metres(self.pin, point) > self.radius_m:
            return None
        route = self.drive.route(snap)
        if route and self.by_walk and self.walks.measure(point) is None:
            return None
        return route

    def attach(self, row, snap, route):
        distance, state = route
        road = self.drive.g.edges[snap.edge][4]
        row.update(driving_km=round(distance / 1000, 3), approach_street=road or None,
                   _distance=distance, _state=state, _snap=snap)
        if self.walks is None:
            return
        if self.by_walk:
            row["_range_m"] = self.walks.measure(coordinates(row))
        elif self.direct:
            row["_range_m"] = metres(self.pin, coordinates(row))
        else:
            row["_range_m"] = distance


class Router:
    def __init__(self, places, roads, walking):
        self.places = places
        self.roads = roads
        self.walking = walking
        self.cached_drive = lru_cache(maxsize=3)(roads.distances)

    def origin(self, q):
        lat = [q[p] for p in ("latitude", "lat") if p in q]
        lon = [q[p] for p in ("longitude", "lon", "lng") if p in q]
        has_address = "address" in q
        if has_address and (lat or lon):
            raise SearchError("Send an address or a coordinate pair, not both.")
        if has_address:
            text = q["address"]
            if not isinstance(text, str) or not 2 <= len(text.strip()) <= 180:
                raise SearchError("Enter an address or a place name.")
            place = self.places.resolve(text)
        else:
            if len(lat) != 1 or len(lon) != 1:
                raise SearchError("Provide latitude and longitude or an address.")
            y = check_number(lat[0], -90, 90, "latitude")
            x = check_number(lon[0], -180, 180, "longitude")
            place = {
                "label": "Dropped pin",
                "latitude": y,
                "longitude": x,
                "source": "pin",
            }
        y, x = coordinates(place)
        if not self.places.boundary.contains(y, x):
            raise SearchError(
                "Outside coverage. Place the pin between Stanley Park, False Creek and Main Street.",
                422,
            )
        name = (
            place["label"]
            if place["source"]
            in (
                "City address",
                "address",
                "facility address",
                "entrance reference",
                "meter block, approximate",
            )
            else ""
        )
        # The named park is an area reference. Arbitrary dropped pins never get this exception.
        broad = (
            has_address
            and norm(text) == "stanley park"
            and place["source"] == "landmark"
        )
        limit = PARK_LANDMARK_LIMIT_M if broad else ORIGIN_LIMIT_M
        snap = self.roads.snap(y, x, name.split(" · ")[-1], max_gap=limit)
        if not snap:
            raise SearchError(
                f"No mapped car road within {limit} m. Move the pin closer to a street.",
                422,
            )
        return place, snap

    def prepare(self, request: SearchRequest) -> Routes:
        origin, start = self.origin(request.destination)
        pin = coordinates(origin)
        # Protect an inclusive km-to-metres round trip at the exact radius.
        radius_m = math.nextafter(request.radius_km * 1000, math.inf)
        direct = request.compact and request.sort != "drive"
        by_walk = request.compact and request.sort == "walk"
        distances = self.cached_drive if request.plan else self.roads.distances
        drive = distances(start, MAX_KM * 1000 if direct else radius_m)
        driver = None
        if request.plan and request.plan.driver:
            _, driver_snap = self.origin(request.plan.driver)
            driver = self.cached_drive(driver_snap, MAX_KM * 1000)
        walks = None
        if request.compact:
            walks = self.walking.to(pin, radius_m if by_walk else math.inf, origin["label"])
        road = self.roads.edges[start.edge][4] or "Unnamed access road"
        if origin["source"] in ("pin", "intersection", "landmark"):
            nearest_label = self.places.nearby_address(*coordinates(origin))
            origin = {
                **origin,
                "nearby_address": nearest_label + ", Vancouver, BC"
                if nearest_label
                else None,
            }

        return Routes(origin, start, road, pin, radius_m, direct, by_walk, drive, walks, driver)
