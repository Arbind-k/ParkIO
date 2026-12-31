# How ParkIO works

ParkIO is a single-process, local web app for Downtown Vancouver. Start in [README](README.md). The core uses Python's standard library, a local zone database and a modern browser. No packages, account, network tiles, service credentials, build system or database migration are required for everyday use. Development checks ran on CPython 3.12.16.

## Request lifecycle

1. `backend/__main__.py` loads the export once. `integrity.py` checks columns, coordinates, keys and relationships. `search.Engine` builds local address, access, place, tariff and street indexes, including a separate walking graph. A malformed required export stops startup. A bad optional calendar produces a warning and leaves manual event mode available.
2. `server.py` serves a fixed asset list, map and health metadata. The browser draws local paths and text on a canvas. Suggestions use the local index after 140 ms of inactivity. Queries from the page use the explicit planner contract in [API documentation](API_DOCUMENTATION.md).
3. `search.py` validates a stay and destination, matches an approach road and screens candidates. `geo.py` provides drive routes. `walking.py` estimates walks. `clock.py`, `restrictions.py` and `pricing.py` handle dates, access and prices. `events.py` evaluates local calendar records.
4. `planner.py` filters and scores the complete screened set with `ranking.py`. It groups repeated addresses, selects a page, then attaches paths and alternative prices. `shortlist.py` retains legacy grouping and serialization. `community.py` keeps tips separate. See [business rules](BUSINESS_RULES.md) and [ranking](RECOMMENDATION_ENGINE.md).
5. `tools.js` reads the stored appearance before the stylesheets load. Its startup handler runs on DOMContentLoaded. Deferred scripts load in dependency order. `app.js` coordinates searches, selection, suggestions and cards. `map.js` draws local paths, markers, parking and relative prices. `controls.js` manages filters, routing, the mobile sheet and time changes. `personal.js` reads saved places, sharing preferences and timers. `style.css` defines the theme and common layout. `planner.css` covers dialogs, mobile layouts and specialised components. See [the UI guide](UI_DESIGN_SYSTEM.md) for interaction rules.

## Resource limits

The threaded loopback server limits concurrent workers to 12, sockets to 15 seconds and JSON bodies to 16 KiB. Planner search uses a three-entry LRU of immutable road searches keyed by matched origin and cutoff. Each engine holds at most 4,096 tariff results and 4,096 walking matches. The client aborts superseded searches and checks a sequence number before rendering. Map repaints are frame-scheduled. Changing theme or selecting a visible result does not request another full search.

The caches trade memory for repeat latency. See [measurements](TESTING.md) for cache misses and peak resident memory. The app never maintains an unbounded cache of complete client responses. Restart the process after replacing a validated snapshot. Check graph vintage, new entrance references, schedule exceptions, occupancy IDs, access notes and snapshot years together. A new city also needs a new projection, coverage boundary, place index, zone, holiday calendar and tariff policy.

## Optional boundaries and rollback

- `--events` and `--sign-ocr` are independent opt-ins. Omit both and restart to disable. Offline observation work never imports a model into the request path.
- To compare with the supplied baseline, stop the process, extract the original archive to a different folder and run `python3 -m backend --port 8080` there. A different port gives a separate browser storage origin. Keep both copies until checks pass.
- For a reviewed branch, return to a clean original branch after stopping the service. If the changes were merged, use a reviewed revert of the merge commit or squash commit under the team's Git process. There is no database rollback. Clear ParkIO browser data only if you explicitly want to delete the local timer and history.

The original [audit architecture](audit/ARCHITECTURE.md) and [asset refresh procedure](backend/README.md) remain available as historical documentation.
