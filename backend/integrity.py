"""Startup checks for the cleaned export. A blank value is never a free tariff."""

from __future__ import annotations

import csv
import gzip
import json
import re
import zlib
from collections import Counter
from datetime import date


def read_csv(path, columns):
    """Fail during startup with the source filename, before serving any prices."""
    try:
        with path.open(encoding="utf-8-sig", newline="") as f:
            reader = csv.DictReader(f, strict=True)
            headers = reader.fieldnames or []
            if any(not col.strip() for col in headers) or len(set(headers)) != len(headers):
                raise ValueError(f"Blank or duplicate column in {path.name}")
            missing = set(columns.split()) - set(headers)
            if missing:
                raise ValueError(f"{path.name} lacks {', '.join(sorted(missing))}")
            return list(reader)
    except FileNotFoundError:
        raise ValueError(f"Missing {path}. Extract the entire ZIP or check --data-root.") from None
    except (csv.Error, UnicodeError) as exc:
        raise ValueError(f"Cannot read {path.name} as UTF-8 CSV ({exc}).") from exc


def read_map(path, required):
    """Identify a missing or damaged map extract by name."""
    try:
        with gzip.open(path, "rb") as source:
            data = json.load(source)
        if not isinstance(data, dict) or any(
            not isinstance(data.get(key), kind) for key, kind in required.items()
        ):
            raise ValueError("Missing or invalid map fields")
        if "map" in required:
            layer = data["map"]
            if (not isinstance(layer.get("labels"), list)
                    or not isinstance(layer.get("paths"), dict)
                    or not isinstance(layer["paths"].get("land"), str)):
                raise ValueError("Missing city map layers")
    except (OSError, EOFError, ValueError, RecursionError, zlib.error) as exc:
        raise ValueError(f"Cannot load {path.name}. Extract the complete backend/assets folder.") from exc
    return data


def unique_by(rows, key):
    out = {}
    for r in rows:
        identifier = r[key]
        if not identifier.strip() or identifier in out:
            raise ValueError(f"Blank or duplicate {key} {identifier!r}")
        out[identifier] = r
    return out


def coordinates(row) -> tuple[float, float]:
    lat, lon = float(row["latitude"]), float(row["longitude"])
    if not (-90 <= lat <= 90 and -180 <= lon <= 180):
        raise ValueError(f"Bad coordinates for {row.get('location_id', 'origin')}")
    return lat, lon


def validate_rows(name, rows, locations):
    """Check the columns used as keys, amounts, times and foreign references."""
    for i, r in enumerate(rows, 2):
        tag = f"{name}.csv line {i}"
        if None in r or None in r.values():
            raise ValueError(f"{tag} has a different field count")
        if "location_id" in r and locations is not None:
            if (
                not (name == "research_leads" and not r["location_id"])
                and r["location_id"] not in locations
            ):
                raise ValueError(f"{tag} unknown location")
        if "latitude" in r and (
            name != "research_leads" or r["latitude"] or r["longitude"]
        ):
            try:
                y, x = coordinates(r)
            except ValueError:
                raise ValueError(f"{tag} invalid coordinates") from None
            if not 49.254 <= y <= 49.325 or not -123.177 <= x <= -123.076:
                raise ValueError(f"{tag} outside road extract")
        if (
            r.get("currency", "CAD") != "CAD"
            or r.get("timezone", "America/Vancouver") != "America/Vancouver"
        ):
            raise ValueError(f"{tag} unsupported currency or zone")
        for field in ("effective_date", "expiration_date", "source_checked_on"):
            if r.get(field):
                try:
                    if date.fromisoformat(r[field]).isoformat() != r[field]:
                        raise ValueError
                except ValueError:
                    raise ValueError(f"{tag} invalid {field}") from None
        if (
            r.get("expiration_date")
            and r.get("effective_date", "") > r["expiration_date"]
        ):
            raise ValueError(f"{tag} reversed dates")
        for field in ("start_local", "end_local"):
            if r.get(field) and not re.fullmatch(
                r"(?:[01][0-9]|2[0-3]):[0-5][0-9]", r[field]
            ):
                raise ValueError(f"{tag} invalid {field}")
        for field in ("minutes", "limit_minutes"):
            if r.get(field) and (
                not re.fullmatch(r"[0-9]+", r[field]) or int(r[field]) <= 0
            ):
                raise ValueError(f"{tag} invalid {field}")
        for field in ("amount_cad", "upper_amount_cad", "approved_2027_cad"):
            if r.get(field) and not re.fullmatch(
                r"[0-9]{1,9}(?:\.[0-9]{1,2})?", r[field]
            ):
                raise ValueError(f"{tag} invalid {field}")
        if r.get("upper_amount_cad") and (
            not r["amount_cad"] or float(r["upper_amount_cad"]) < float(r["amount_cad"])
        ):
            raise ValueError(f"{tag} reversed range")
        if name == "park_board_2027" and (
            not r["approved_2027_cad"] or float(r["approved_2027_cad"]) <= 0
        ):
            raise ValueError(f"{tag} invalid approved amount")
        if (
            name == "parking_rates"
            and not r["amount_cad"]
            and r["use_policy"] != "hold"
        ):
            raise ValueError(f"{tag} unpriced rate without a hold")


def reconcile(locations, meters, hours, rates, restrictions, free, offers):
    if set(locations) != set(hours):
        raise ValueError("Hours must cover every location")
    if set(meters) != {k for k, t in locations.items() if t["kind"] == "street_meter"}:
        raise ValueError("Location and meter keys disagree")
    for k, m in meters.items():
        if coordinates(m) != coordinates(locations[k]):
            raise ValueError(f"Conflicting meter coordinates {k}")
    for rows, count in [
        (rates, "rate_count"),
        (restrictions, "restriction_count"),
        (free, "free_offer_count"),
    ]:
        actual = Counter(r["location_id"] for r in rows)
        for k, t in locations.items():
            if int(t[count]) != actual[k]:
                raise ValueError(f"{k} disagrees on {count}")
    index = unique_by(rates, "rate_id")
    for row in [*free, *offers]:
        rate = index.get(row["rate_id"])
        if not rate or any(
            row[k] != rate[k]
            for k in (
                "location_id",
                "amount_cad",
                "start_local",
                "end_local",
                "days",
                "limit_minutes",
                "eligibility",
                "use_policy",
                "effective_date",
                "expiration_date",
            )
        ):
            raise ValueError("Offer inconsistent with tariff " + row["offer_id"])
