# How a search reaches the map

Use this request to follow a single trip through the code. The comparison runner fixes the Vancouver clock at noon on January 1, 2027. The visit starts two weeks later. The browser also sends the current profile, filters, sort, offset and focus. This smaller equivalent uses their defaults.

```json
{
  "view": "planner",
  "address": "Rogers Arena",
  "arrival": "2027-01-15T18:00",
  "duration_minutes": 120,
  "radius_km": 1.5
}
```

## Follow the request

All paths below start in `backend/`. In the original version, most server work lived inside `search.Engine` and five scripts shared browser globals. Start in `search.py` for the new server sequence and `static/app.js` for the browser connections.

| Boundary | Input, output and state |
| --- | --- |
| Browser → HTTP | `static/search.js` reads the form and `state.js` trip, increments a revision and sends the planner request through `api.js`. Paging and search share a cancellation controller. Suggestions and time previews have separate controllers. |
| HTTP → engine | `server.py` validates a JSON POST to `/api/search` up to 16 KiB, then calls `Engine.search`. A `SearchError` keeps its status and returns `error` and `suggestions`. `map_context.py` supplies drawing geometry for the separate map endpoint. |
| Parse → resolve | `request.parse_request` works on a copy and returns a `SearchRequest` with a `Stay` and optional `Plan`. `routing.Router.prepare` resolves Rogers Arena through `geo.Places` at 49.277919, −123.109019 and snaps it to the road graph. Each search gets its own `Routes`. |
| Route → quote | `candidates.Collector` walks the screened inventory in source order. It checks later meter waivers before discarding a current quote or duplicate. It builds local groups for prices, unknowns, event products, conditional offers and unverified tips. `pricing.py` prices the complete stay. |
| Quote → rank | `planner.candidates` applies calendar overrides and `filters.qualifies`. `ranking.rank` scores the 440 eligible records. `planner.rank_and_page` keeps winners and focused IDs during address grouping, applies the value lineup and selects 10 of the 235 remaining options. |
| Rank → page | `shortlist.build` formats cards and routes. `planner.page_details` adds comparisons for the page. `planner.summarize` uses the whole lineup for recommendations and heat points. Station IDs such as `easy-62~PP01` distinguish entrances. |
| Response → browser | Only the current revision can commit a result to `trip.data`. `static/results.js` renders the page. Cards and map markers call `selection.js` → `selectRow`. `map.js` reads the selected option and drive mode, owns the camera and pointer gestures, and uses `basemap.js` for background layers. A rejected pin keeps the last accepted destination and cards. |

## Read the three views

| Request | Default ordering | Result for this snapshot |
| --- | --- | --- |
| Omit `view` | Cheapest | `results.py` counts 188 paid records before limiting that group to five. The lowest price is CAD 2.00 at `i1888`. |
| `"view": "compact"` | Nearest | `shortlist.py` returns five options. First is `cov-280613`, 0.06 km straight-line and 1.70 km by road. |
| `"view": "planner"` | Value | Best Value and Cheapest are `i1888` at 605 Expo Boulevard. Closest is `cov-280613`. Recommendations persist across pages. |

The full view and drive sort use a road-distance limit. Other compact and planner searches start with an unrounded straight-line radius. Walk sort also requires a walking route within range. The optional driver has a separate road tree. Missing walk data stays unavailable. `Engine.compare_all` is an uncapped offline check only.

## State and rule ownership

- **Startup.** `inventory.py` selects one export layout, uses `integrity.py` to validate and reconcile it, indexes stations and loads the two map assets. `access.py` provides entrance references. Six meters with mismatched approach streets remain screened out in this export. Engine attributes expose the existing indexes for offline callers.
- **Each search.** The engine shares the inventory, calendar and bounded quote and drive caches. Treat entries as read-only. Search rows, flags, route descriptions and response details belong to the request. The tests edit returned charges, warnings and coordinates and repeat the same search.
- **Billing.** `pricing.facility_estimate` selects eligible products, clips windows, splits intervals, preserves continuous purchases and compares caps and passes in cents. A missing amount stays null. A qualifying early bird may stand alone. A 24-hour ticket can only improve a known price. Tax status is internal, so warning wording cannot change budget eligibility. Extra tax disqualifies a budget match. A request to check tax keeps the original estimate eligible.
- **Repricing.** `planner.alternatives` checks the entire shifted stay. Missing waiver coverage omits that time. A closure, changed tax basis or failed budget leaves a null comparison. Conditional offers require separate eligibility and reports never become ranked prices.
- **Browser lifetime.** `state.js` holds the accepted trip and selection. `controls.js`, `time.js` and `sheet.js` handle filters, previews and mobile layout. `storage.js` retains the `parkio:v1:` keys. `theme.js` runs before styles load. The remaining modules start through `app.js` and must appear in `server.STATIC`.

## Make a change

**Meter rule.** Start with a failing case in `tests/test_rules.py`. Edit the window constants and `meter_band` in `pricing.py` for tariff timing, `meter_estimate` for arithmetic or `meter_quote` for payment uncertainty. Check the minute on each side of the boundary, midnight and the delayed zero-budget search. Keep published tariffs in the CSVs.

**Planner filter.** Add the key and input checks in `filters.py` and implement eligibility once in `qualifies`. If it needs a new site attribute, populate it in the inventory. Exercise current and shifted stays, then wire the form in `static/index.html`, chips and form handling in `controls.js`, and shared-link validation in `personal.js`. Run the checks in the README and review every changed response before updating any expected values.
