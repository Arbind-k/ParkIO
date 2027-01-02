"""Verified entrance references, street hints and public location labels."""

import re
from functools import lru_cache
from urllib.parse import urlencode

from .geo import norm, street
from .integrity import coordinates


def pretty_block(label):
    label = label.title()
    return re.sub(r"^(\d+(?:-\d+)?) ", r"\1 block of ", label)


# A confirmed street takes priority over a closer but unrelated cross street.
# The named match must still fit the same 80 m limit as every other access.
REQUIRED_APPROACHES = frozenset(
    {
        "a9113",
        "a9149",
        "i116",
        "i2377",
        "precise-the-post-l5-l6",
        "precise-the-post-p1-p2",
    }
)

# Operator entrance notes that omit the street suffix or refer to a cross street.
ACCESS_STREETS = {
    "easy-161": "Expo Boulevard",
    "i118": "West Hastings Street",
    "i1790": "Pantages Lane",
    "i808": "Helmcken Street",
    "i1338": "Abbott St",
    "i1875": "Abbott St",
    "i1880": "Hornby St",
    "i696": "Smithe St",
    "i952": "Smithe St",
    "i723": "Burrard St",
    "i2354": "Prior St",
    "i1260": "Marinaside Crescent",
    "a9051": "Seymour St",
    "a9036": "Alberni St",
    "a9118": "West Cordova St",
    "i1292": "West Waterfront Rd",
    "precise-1501-haro-street": "Rosemary Brown Lane",
    "precise-1755-haro-street": "Rosemary Brown Lane",
}


def hint(site):
    entrance = site.get("entrance", "")
    # Named access roads override a building address. Match whole street tokens.
    if site.get("kind") == "street_meter":
        return site["address_label"]
    if site.get("location_id") in ACCESS_STREETS:
        return ACCESS_STREETS[site["location_id"]]
    if entrance.lower().startswith(("alley between", "laneway behind")):
        return ""
    if re.fullmatch(r"\d+ [a-zA-Z .]+", entrance):
        return entrance
    match = re.search(
        r"\b((?:[EWew] |West |East )?[A-Za-z]+ (?:street|st|blvd|rd|ave|way|dr))\b",
        entrance,
        re.I,
    )
    if match:
        return match.group(1)
    if "alley" in entrance.lower() or "lane" in entrance.lower():
        return ""
    return site["address_label"] if re.match(r"^\d+ ", site["address_label"]) else ""


@lru_cache(maxsize=2048)
def source_link(x, y):
    return "https://www.google.com/maps/search/?" + urlencode(
        {"api": 1, "query": f"{x},{y}"}
    )


def row_address(site, station=None):
    if station:
        return f"{station['name']}, Stanley Park"
    if site["kind"] == "street_meter":
        return pretty_block(site["address_label"])
    return site["address_label"]


def access_references(locations, osm):
    """Keep source rows intact. Only replace these two known misplaced pins."""
    sites = locations.copy()
    plaza = locations.get("i2377")
    if (
        plaza
        and coordinates(plaza) == (49.2862977, -123.1145522)
        and norm(plaza["address_label"]) == "655 richards st"
    ):
        points = {
            (y, x)
            for label, y, x in osm["addresses"]
            if norm(label) == "655 richards st"
        }
        if len(points) == 1:
            y, x = points.pop()
            sites["i2377"] = dict(
                plaza,
                latitude=y,
                longitude=x,
                access_note="Approximate address point for 655 Richards St. The listing pin conflicts with the address. Confirm the driveway and current access.",
            )

    upper = locations.get("precise-the-post-l5-l6")
    lower = locations.get("precise-the-post-p1-p2")
    if (
        upper
        and lower
        and coordinates(upper) == (49.2808154, -123.1145079)
        and coordinates(lower) == (49.2803051, -123.1139637)
        and street(upper["entrance"]) == street(lower["entrance"]) == "hamilton st"
    ):
        sites["precise-the-post-l5-l6"] = dict(
            upper,
            latitude=lower["latitude"],
            longitude=lower["longitude"],
            access_note="Approximate Hamilton St approach shared with the lower levels. The operator lists conflicting street numbers. Confirm the upper ramp.",
        )
    return sites
