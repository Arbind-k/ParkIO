# Local HTTP API

Default base URL is [http://127.0.0.1:8000](http://127.0.0.1:8000/). Keep the service on loopback. Use UTF-8, JSON objects and a single Content-Length. Clients must tolerate optional fields being absent.

| Endpoint | Request | Result |
| --- | --- | --- |
| GET /api/health | None | Snapshot and road dates, source counts, Vancouver time, offset table, legacy defaults, supported years, `sign_ocr`, `calendar_loaded` and `live_availability` flags |
| GET /api/map | None | Paths and labels for the local map |
| GET /api/suggest?q=Rogers | URL-encoded query up to 180 characters | `suggestions` array. Shorter than two trimmed characters returns an empty list |
| POST /api/search | application/json, at most 16 KiB | Detailed, compact or planner response |
| POST /api/sign | Optional loopback grayscale raster | Editable OCR text or an error |

## Run a planner query

```sh
curl -sS http://127.0.0.1:8000/api/search \
  -H 'Content-Type: application/json' \
  -d '{"view":"planner","address":"Rogers Arena","arrival":"2026-12-28T10:00","duration_minutes":120,"radius_km":1.5,"sort":"value","profile":"balanced","filters":{"budget":10,"walk_minutes":10},"offset":0,"limit":8}' \
  | python3 -m json.tool
```

Omit `view` to keep detailed results grouped by price basis and the cheapest-by-default road search. Use `"view":"compact"` for the original nearest-by-default shortlist. Neither requires a new field. See the [existing response reference](backend/README.md) for both. Event calendar overrides, personalized scoring and expanded paging apply to the planner view only.

| Planner input | Rules |
| --- | --- |
| `address` or `latitude` and `longitude` | Address or venue 2–180 characters, or a numeric WGS84 destination within coverage. Use one method. Coordinate aliases are `lat` and `lng` or `lon`. |
| `arrival` | ISO date and time to a whole minute. Without offset uses Vancouver local time. The default is the current local minute. |
| `duration_minutes` and `radius_km` | Integer 1–1440, default 120. Number 0.01–12, default 1.5. See [distance modes](RECOMMENDATION_ENGINE.md). |
| `event`, `holiday`, `include_tips` | Event is unknown, regular or event. Holiday is an optional Boolean for the start date. Tips default to true. |
| `sort` | value by default, nearest, cheapest, walk or drive |
| `profile` and `weights` | balanced, money, walking, driving or custom. Custom requires exactly cost, walk, availability and drive with numeric values from 0–100. Omit weights for presets. |
| `driver` | Optional object with latitude and longitude. Supplies a second driving origin. |
| `limit`, `offset` and `focus` | Integer 1–20, default 8. Offset 0–100000, default 0. A matching ASCII result ID up to 150 characters selects the page containing it. |
| `filters.budget` and `filters.under` | CAD 0–10000, at most two decimals. Boolean under selects a strict upper limit and requires a budget if true. |
| `filters.walk_minutes` and `filters.walk_metres` | Inclusive integers 0–300 and 0–20000, respectively. |
| `filters.type` and `filters.height_m` | all, street, lot, parkade or private. Optional height 0.1–6 m. |
| `filters.open_24h`, `filters.card` and `filters.known_price` | Optional Booleans for explicit public access, credit-card meters and priced stays. |

## Interpreting the result

The planner returns `destination`, `arrival`, `departure`, Unix second fields `arrival_epoch` and `departure_epoch`, `duration_minutes`, `currency`, `sort`, `distance_basis`, `event_parking`, `filters` and `calculation_ms`. Timing covers backend computation.

- `eligible_records` counts screened and filtered records before grouping. `total` counts grouped stops, `priced` those with a number and `supported` the comparable subset. `offset` indexes the returned page. Read the next page at offset plus the length of `options` while below total.
- `recommendations` maps award names to IDs, addresses and totals. `weights` contains the effective normalized weights. `drive_basis` distinguishes a separate driver distance from an omitted drive score.
- `options` includes stable ID, address, operator, price status, nullable `estimated_total_cad`, charges, warnings, access, verification dates, badges, utility, comparison, distances and paths. `status` may be paid, waived or confirm. Read `needs_check` and `details` before displaying an estimate. Station IDs can be suffixed with `~`. Travel paths are arrays of [latitude, longitude] pairs. Missing paths have no inferred lengths.
- `alternatives` holds starts, offset minutes, nullable same-stop totals and boundary flags. `later` and `free_later` appear only when applicable. `heat` lists [latitude, longitude, total, band, area, ID] for comparable stops. `events` lists nearby overlaps. `reddit` and `tips` are optional and separate.
- Availability at both levels is `{"status":"unavailable","probability":null}`. The [six captured planner responses](verification/after/case0.json) start at case0.json. See the corresponding [compact baseline](verification/before/case0.json).

## Optional calendar

Start with `python3 -m backend --events /absolute/path/calendar.json`. Supply an authorized local UTF-8 JSON array no larger than 1,000,000 bytes with up to 500 objects. Use Vancouver Convention Centre East or Vancouver Convention Centre West to resolve separate entrances. Each record needs a nonempty `name`, resolvable `venue`, `start`, `updated` and HTTPS `source`. Use whole-minute ISO times. Supply `end` when confirmed. Optional `closed_ids` and `event_rate_ids` are arrays of known location IDs and require an end. Closures take precedence. A rate override withholds the ordinary total for the entire overlapping visit. No guessed surcharge is applied.

An event with no end is a warning only when its start falls in the stay. Warnings use a 1,000 m straight-line threshold from the destination or parking point. The adapter reads once on startup, never fetches the source and does not authenticate the publisher. Validate provenance, freshness and usage rights before loading the file. A rejected file leaves manual mode available. Restart after any change.

## Optional sign reading

Install Tesseract with English language data separately and run `python3 -m backend --sign-ocr` on localhost. The browser accepts JPEG, PNG and WebP up to 8,000,000 bytes. It checks size and contrast, strips metadata through rasterization and sends `application/octet-stream` with `X-Width` and `X-Height`. Each dimension is 100–1280. The body is exactly width × height bytes of grayscale. The local process permits one OCR worker and a 10-second extraction timeout. Check the returned `text` manually before evaluating. Typed text remains available without OCR.

## Failure handling

Structured errors carry `error` and `suggestions`. Expect 400 for malformed values, 403 for disabled OCR, 404 for a missing place or endpoint, 405 for an unsupported method on a known route, 409 for ambiguous locations, 411 for missing length, 413 for excessive size, 415 for incorrect media type, 422 for a bad road match or unclear sign, 429 for busy OCR and 503 for failed OCR. A valid empty search returns 200. Production deployment requires a separate review of hosting, access control and data rights.
