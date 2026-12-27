"""Snapshot evidence. An unknown or unparsed term never establishes permission."""
from __future__ import annotations

import re
from decimal import Decimal
from .clock import Stay, matches, minute, GATES

WEEKDAYS = {day+"s": day[:3] for day in
            ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")}
HEIGHT = re.compile(r"""\b(\d{1,2})\s*(?:'|ft)\s*(?:-?\s*(\d{1,2})\s*(?:"|in))?""", re.I)


def interval_conflicts(rows, stay: Stay):
    """Report overlapping posted intervals, including previous-night restrictions."""
    conflicts = []
    for rule in rows:
        days = WEEKDAYS.get(rule["days"], rule["days"])
        unknown = rule.get("requires_day_check") == "TRUE" or days in (
            "", "unspecified", "verify posted days")
        if rule.get("all_day") == "TRUE":
            start, end = 0, 1440
        elif rule.get("start_local") and rule.get("end_local"):
            start, end = minute(rule["start_local"]), minute(rule["end_local"])
            if end <= start:
                end += 1440
        else:
            start, end, unknown = 0, 1440, True
        for d in range(-1, (stay.end - 1) // 1440 + 1):
            lo, hi = start + 1440*d, end + 1440*d
            if lo < stay.end and hi > stay.start and (unknown or matches(days, stay, d)):
                conflicts.append(dict(restriction=rule["restriction"],
                                      begins=stay.stamp(max(stay.start, lo)),
                                      status="check_days" if unknown else "conflict"))
    return conflicts


def clearance_m(hours: str):
    """Use only one unambiguous height. Multi-level and entrance-dependent limits need review."""
    if not re.search("height|clearance", hours, re.I):
        return None
    entries = HEIGHT.findall(hours)
    if len(entries) != 1 or re.search(r"\bp\d level\b|gated underground", hours, re.I):
        return None
    feet, inch = entries[0]
    inches = int(inch or 0)
    if inches > 11:
        return None
    return float(Decimal(int(feet)*12 + inches) * Decimal("0.0254"))


def attributes(site, hours, meter):
    text = site["hours_or_gate"].lower()
    public = site["access"] == "public" and not meter
    all_day = public and site["location_id"] not in GATES and (
        hours["window_type"] == "all_day" and hours["hours_basis"] == "listed_access"
        or text.startswith(("24 hours.", "open 24 hours/day, 7 days/week.", "monthly area gated. lot open 24/7."))
        or ("24/7" in text and not re.search("monthly|hotel|guest|tenant", text)))
    private_site = public and site.get("ownership_evidence") in ("private complex", "private parkade")
    parkade = not meter and ("parkade" in site["name"].lower() or "parkade hours" in text
                             or site.get("ownership_evidence") == "private parkade")
    return dict(private_site=private_site, open_24h=bool(all_day), clearance_m=None if meter else clearance_m(text),
                parking_type="street" if meter else "parkade" if parkade else "lot",
                credit_card=bool(meter and meter["credit_card"] == "TRUE"),
                source_checked_on=site["source_checked_on"],
                last_verified_date=site.get("last_verified_date") or None,
                verification=site["verification_status"],
                limited_access=site["access"] != "public",
                access_uncertain=not (meter or all_day or site["location_id"] in GATES
                    or (hours["hours_basis"] == "listed_access" and hours["days"] != "unspecified")))
