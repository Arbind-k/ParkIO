"""Access warnings and the full view. Rank all rows before limiting the response."""

from copy import deepcopy
from datetime import timedelta

from .access import hint
from .candidates import later_prices
from .geo import metres, street
from .integrity import coordinates

CAUTION_GAP_M = 40


def by_distance(r):
    return (
        r["_distance"],
        r.get("location_id", ""),
        r.get("station_id") or "",
        r.get("offer_id", ""),
        r.get("lead_id", ""),
    )


def by_cost(r):
    return (r["estimated_total_cad"], *by_distance(r))


def first(lst):
    return lst[0] if lst else None


def annotate(row, sites, routes):
    roads = routes.drive.g
    point = row["_snap"]
    if "access_point" in row:
        return
    site = sites.get(row.get("location_id"))
    expected = street(hint(site)) if site and not row.get("station_id") else ""
    mismatch = bool(expected and expected != roads.names[point.edge])
    edge = roads.edges[point.edge]
    flagged = (
        bool(site and site.get("access_note"))
        or point.gap > CAUTION_GAP_M
        or mismatch
        or edge[-1] in ("service", "trunk")
        or "viaduct" in edge[4].lower()
    )
    row["warnings"] = list(row["warnings"])
    if "meter_payment" in row:
        row["meter_payment"] = dict(row["meter_payment"])
    if site and site.get("access_note"):
        row["access_note"] = site["access_note"]
        row["warnings"].append(row["access_note"])
    elif flagged:
        row["warnings"].append(
            "Approximate access. Check the entrance, street and level before driving."
        )
    if mismatch:
        row["warnings"].append(
            "The approach differs from the listed street or entrance reference."
        )
    row.update(
        access_point=point.point,
        destination_snap_m=round(point.gap, 3),
        drive_m=round(row["_distance"], 6),
        straight_line_m=round(metres(routes.pin, coordinates(row)), 3),
        access_confidence="review" if flagged else "approximate",
        price_status="estimate"
        if row.get("estimated_total_cad") is not None
        else "unknown",
    )


def summary(r, inventory, routes):
    if not r:
        return None
    annotate(r, inventory.route_sites, routes)
    return {
        k: r.get(k)
        for k in (
            "location_id",
            "station_id",
            "name",
            "address",
            "nearby_address",
            "side",
            "latitude",
            "longitude",
            "map_url",
            "source_url",
            "driving_km",
            "drive_m",
            "straight_line_m",
            "access_point",
            "destination_snap_m",
            "access_confidence",
            "access_note",
            "approach_street",
            "availability",
            "price_status",
            "estimated_total_cad",
            "price_basis",
            "entrance",
            "kind",
            "operator",
            "hours",
            "discount",
            "savings_cad",
            "conditions",
            "payment_zone",
            "meter_payment",
            "warnings",
        )
    }


def winners(bins, sort, inventory, routes):
    for items in bins.values():
        items.sort(key=by_distance)
    paid = bins["paid"]
    nearest = first(paid)
    cheapest = min(paid, key=by_cost, default=None)
    if sort == "cheapest":
        paid.sort(key=by_cost)
    return dict(
        nearest_no_meter_fee=summary(first(bins["no_meter_fee"]), inventory, routes),
        nearest_paid=summary(nearest, inventory, routes),
        cheapest_paid=summary(cheapest, inventory, routes),
    )


def format_rows(bins, request, inventory, routes, uncapped):
    for key, items in bins.items():
        if not uncapped:
            del items[request.limit:]
        for r in items:
            annotate(r, inventory.route_sites, routes)
            r.pop("_tax", None)
            r.pop("_distance")
            # Only the selected rows need detached mutable pricing details.
            for field in ("breakdown", "tariffs", "event_rates", "schedule"):
                if field in r:
                    r[field] = deepcopy(r[field])
            if key == "paid":
                r["cheaper_starts_today"] = later_prices(inventory, r, request.stay)
            point = r.pop("_snap")
            r["road_path"] = routes.drive.path(point, r.pop("_state"))


def notices_for(routes, s, bins):
    origin, start, road = routes.origin, routes.start, routes.road
    notices = [
        "Driving distance follows the mapped car roads between the matched points. Dotted gaps are excluded. No walking route, live vacancy, traffic or temporary closures.",
        "Prices are estimates in CAD. Check the signs, vehicle eligibility and any gate or event conditions.",
    ]
    start_edge = routes.drive.g.edges[start.edge]
    caution = (
        origin.get("address_spread_m", 0) > CAUTION_GAP_M
        or start.gap > CAUTION_GAP_M
        or start_edge[-1] in ("service", "trunk")
        or "viaduct" in road.lower()
    )
    if caution:
        notices.insert(
            0,
            f"Drive starts on {road}, {start.gap:.0f} m from your pin. Verify the street and level or move the pin.",
        )
    if origin.get("address_spread_m"):
        spread = origin["address_spread_m"]
        notices.insert(
            0,
            f"Multiple civic points span {spread:.0f} m. Verify the pin or drag it to the desired entrance.",
        )
    if s.date_at((s.end - 1) // 1440).year == 2027:
        notices.append(
            "2027 search uses the approved Park Board changes where available. Other prices use the 2026 snapshot unless dated."
        )
    if not bins["paid"] and not bins["no_meter_fee"]:
        notices.insert(
            0,
            "Prices need confirmation. Check the app or machine before parking."
            if bins["check_price"]
            else "No eligible priced option in range for this stay. Try a larger driving radius or a shorter stay.",
        )
    return notices, caution


def build(inventory, request, routes, bins, delayed, *, uncapped):
    origin, start, road = routes.origin, routes.start, routes.road
    s = request.stay
    best = winners(bins, request.sort, inventory, routes)
    counts = {name: len(items) for name, items in bins.items()}
    format_rows(bins, request, inventory, routes, uncapped)
    notices, caution = notices_for(routes, s, bins)
    return dict(
        origin={
            **origin,
            "road": road,
            "road_point": start.point,
            "snap_distance_m": round(start.gap, 3),
            "snap_confidence": "review" if caution else "approximate",
        },
        distance_basis="shortest_mapped_drive_excluding_snap_gaps",
        arrival=s.arrival.isoformat(timespec="minutes"),
        departure=(s.arrival + timedelta(minutes=s.duration)).isoformat(
            timespec="minutes"
        ),
        currency="CAD",
        timezone="America/Vancouver",
        holiday=s.holiday(),
        event=s.event,
        sort=request.sort,
        radius_km=request.radius_km,
        duration_minutes=s.duration,
        live_availability=False,
        as_of=inventory.data_date,
        counts=counts,
        best=best,
        free_later=delayed,
        notices=notices,
        **bins,
    )
