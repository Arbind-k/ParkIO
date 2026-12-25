"""Sourced, unranked Reddit reports. Only ParkIO rates can supply a stay price."""

from urllib.parse import urlsplit

from .geo import norm


def reddit_link(row):
    try:
        url = urlsplit(row.get("source_url") or "")
        host = (url.hostname or "").lower()
    except ValueError:
        return False
    return (url.scheme in ("https", "http")
            and (host in {"reddit.com", "redd.it"} or host.endswith(".reddit.com"))
            and not url.username)


def extra_reports(locations, existing):
    """Add a stadium lead only if the matching public lot exists in this export."""
    for key, lot in locations.items():
        if norm(lot["address_label"]) not in {"180 keefer st", "180 keefer street"}:
            continue
        if "easypark" not in norm(lot.get("operator", "")).replace(" ", ""):
            continue
        if any(r.get("location_id") == key and reddit_link(r) for r in existing):
            continue
        yield dict(
            lead_id="reddit-keefer-parkade", topic="reddit_checked", location_id=key,
            place="Chinatown Plaza · 180 Keefer St",
            reported_terms="A fan suggested this parkade for a lower-cost walk to BC Place.",
            issue="Check the posted event rate before you park.",
            source_url="https://www.reddit.com/r/CFL/comments/1grm2by/",
            cross_check=lot.get("source_url"),
            latitude=lot["latitude"], longitude=lot["longitude"], compact_only=True,
        )
        return


def eligible_prices(bins):
    """Match an exact facility only. A station, rumour or event range is not a quote."""
    prices = {}
    for row in bins["paid"]:
        key = row.get("location_id")
        amount = row.get("estimated_total_cad")
        if not key or row.get("station_id") or amount is None or amount <= 0:
            continue
        if key in prices:
            prices[key] = None  # Ambiguous rate or entrance.
            continue
        prices[key] = row
    return prices


def reports(bins, query, maximum):
    if not query["include_tips"]:
        return []
    prices = eligible_prices(bins)
    leads = []
    for row in bins["community_tips"]:
        if not reddit_link(row):
            continue
        key = row.get("_related")
        rate = prices.get(key)
        if rate and query.get("event") == "event" and rate.get("event_sensitive"):
            rate = None
        leads.append((row, rate))

    # Put the cheapest comparable lead first. Keep customer-only reports,
    # corrections and reports without an applicable price close to the pin.
    def rank(pair):
        row, rate = pair
        return (row["_range_m"], row["lead_id"])

    leads.sort(key=rank)
    priced = [p for p in leads if p[1]]
    if priced:
        cheapest = min(priced, key=lambda p: p[1]["estimated_total_cad"])
        leads.remove(cheapest)
        leads.insert(0, cheapest)
    seen = set()
    result = []
    for row, rate in leads:
        key = norm(row["address"])
        if key in seen:
            continue
        seen.add(key)
        result.append((row, rate))
        if len(result) == maximum:
            break
    return result
