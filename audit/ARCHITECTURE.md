# ParkIO architecture and data flow

The application is an offline, read-only Python service with a canvas frontend. It uses the cleaned CSV export plus two compressed local assets. Python loads the snapshot once per engine. Requests create independent search state. No SQLite connection, remote map key or network geocoder is required.

## File responsibilities

| Component | Inputs and dependencies | Work and output |
| --- | --- | --- |
| `backend/__init__.py`, `__main__.py` | Python module command, optional host, port and export directory | Check directory, load Engine, bind the HTTP server, print readiness and close on interrupt. The package initializer is intentionally small. |
| `backend/server.py` | Standard library HTTP and JSON, Engine, three static assets | Load static bytes and encoded map once. Validate methods, content, lengths and JSON. Serve the map, health, suggestions and searches. |
| `backend/integrity.py` | CSV dictionaries, types and location identities | Check identifiers, coordinate bounds, dates, currency, time zone, intervals, relationships, counts and offer/rate agreement. Raise on invalid inputs. |
| `backend/geo.py` | City, OSM, local place hints, WGS84 endpoints | Name normalization, coverage bands, civic references, candidate projection, graph traversal and geometry. |
| `backend/clock.py` | Vancouver local time or offset instants, dates, holidays, curated access and hours records | Calendar, minutes, day matching, effective dates and gate coverage. |
| `backend/pricing.py` | Stay, matched site, rates, hours, benefits and station metadata | Charge parts, capped total, provenance, supported discounts and warnings. An unsupported quote is absent. |
| `backend/search.py` | Validated requests, indexes, tariffs and graph | Build candidates, filter, calculate distances and prices, deduplicate, rank, summarize and serialize display records. |
| `backend/static/index.html`, `style.css` | Browser form controls and layout rules | Inputs for address, arrival, duration, drive limit, sort and event mode. Canvas, tabs and responsive results. No design replacement. |
| `backend/static/app.js` | HTTP responses, CSS pixels, pointer and keyboard events | Coordinate inversion, lookups, input sequencing, route drawing, selection and fee details. |
| `backend/assets/city.json.gz` | Offline output of build_city | Address and intersection points, exterior rings, projected canvas paths and labels. |
| `backend/assets/roads.json.gz` | Offline output of build_roads | Nodes, direction masks, OSM way IDs, street classes, via-node restrictions, addresses and landmarks. |
| `backend/tools/build_city.py` | Six named City exports plus area vertices, Shapely | Reconstruct land, buffer coverage, clip simplified outlines and save projected paths. The unit of the 0.00155 buffer is degrees. |
| `backend/tools/build_roads.py` | OSM PBF, osmium | Select motor-vehicle segments, filter access and barriers, restrict to a central strongly connected component, remap node IDs and write local compressed JSON. |
| `backend/tests/test_backend.py`, `test_audit.py` | Standard library unittest and bundled data | Original comparison suite plus defect witnesses, request, data, calendar, geometry, caching and concurrency tests. |
| Root and backend README, licences, ignore file | Human readers and tooling | Launch, API semantics, copyrights and local exclusions. The empty test initializer marks a package. |
| `data/` | Earlier guide and exports | Historical reference with offline HTML, JSON, SQLite, GeoJSON, 22 CSVs and VS Code workspace settings. It is outside the live execution path. |
| `ParkIO_Cleaned_Data/` | Named files below | Application source tables, transformation history, evidence and offline validation. Most tables are archival. |
| `audit/` | Frozen original sources, executable checks and evidence | Reproduction, comparison and release decision. No production module imports this directory. |

The [input catalogue](evidence/before/inventory.csv) and [output catalogue](evidence/after/inventory.csv) contain per-file hashes, sizes, purpose and structural counts. Counts denote CSV rows excluding headers, text lines, feature records, SQLite tables, PDF pages, or a representative primary collection for JSON. For wider schema context use the cleaned export's data dictionary, mapping and table relationships.

## Startup and field lineage

- `01_Cleaned_Data/parking_locations.csv` anchors location ID, pin, label, entrance note, vehicle, operator, area, access class, verification, source URL, zone, gate description and use policy. A zone can cover more than one bay. An operator coordinate is often a property reference.
- `parking_meters.csv` supplies screening flags, service state and side. `parking_restrictions.csv` supplies a conservative exclusion set. A restricted meter remains excluded even if a particular time might be permitted. `parking_hours.csv` distinguishes access from a mere fee period. The gate overrides in clock.py encode reviewed prose by stable ID.
- `parking_rates.csv` supplies products, dates, amount and upper amount, billing unit, terms, eligibility, season, policy, verification and source ID. Increment prices and explicit caps are separate products. `free_parking.csv` supplies the explicit overnight shortlist. The benefit subset is interpreted once through `conditional_offers.csv`.
- `stanley_park_stations.csv` substitutes station coordinates and warnings for the aggregate lot 62 pointer. Bus, disputed and closed records are skipped. `07_Historical_Data/park_board_2027.csv` provides selected future lot 62 and 65 values. The unresolved 63 group is withheld in 2027.
- `05_Manual_Review/research_leads.csv` supplies location-resolvable tips. They remain outside all monetary ranks. Prior reports, change logs, historical snapshots and authority tables help review claims but are never fee fallbacks.
- The city index has 3,232 civic rows and 389 junctions. The OSM asset adds 7,864 possible addresses and 5,481 place names before filtering. City data has priority over duplicate OSM address records. Address normalization folds accents, case, suffixes, compass directions, apartments and punctuation. Identical names may require a 409 choice. Suggestions rank exact, prefix, substring and token matches. Nearby civic labels are approximate, within 100 m, with normalized street matching on meters.
- Every ordinary parking candidate gets a road point at load time. Address and entrance overrides guide matching. The engine retains 703 matched option tuples including station expansion. Of 535 screened meters it quarantines six road-name mismatches, leaving 697 tuples before routing, price checks and deduplication. Location IDs and station IDs have different scopes.

## From a pointer event to a result

1. The browser requests `/api/health` and `/api/map` at launch. It displays the local arrival minute and the saved map. Submitting an address sends its text. A selected duplicate or intersection can send an explicit coordinate pair. Autocomplete uses a 150 ms debounce and its own sequence number.
2. A canvas press uses client coordinates minus the canvas rectangle. The browser removes viewport translation and zoom, then reverses the stored affine map projection to produce latitude and longitude. A drag moves the pin tip by the pointer delta. A background drag pans. A tap on a numbered marker selects the corresponding record. Offset labels retain stems at the real coordinate.
3. A filter change or dropped pin starts a new search. Edits, invalid filters and drag motion invalidate any older response and clear markers. The request includes the chosen origin, minute, duration, maximum drive, event mode, sort and row limit. The server receives JSON on `POST /api/search`. The UI asks for eight rows per group.
4. The server accepts up to 16 KiB and requires a single body length. The engine rejects extra fields, mixed address and coordinates, duplicate coordinate aliases, invalid numbers and invalid times. Search uses the named Vancouver zone and an explicit post-transition UTC−7 rule. Intervals are half-open. Dates must cover every occupied minute. Limits range from one minute through 24 hours and 10 m through 12 km.
5. The origin must be strictly inside a supported ring. Road matching filters by geometric gap, then ranks street agreement, road class, viaduct name and proximity. No connector is billed as a drive. Coverage rejection or a missing start road returns 422.
6. Dijkstra computes one tree for the origin. The main loop reads the distance to each eligible candidate, skips unreachable or over-radius endpoints, and prices the stay. Caches key on stable record, station and complete Stay, including time, duration, event and holiday override. Road paths and user searches remain request-local.
7. Separate bins hold paid, price confirmation, waived meter, conditional, tip and event results. A separate delayed-start check uses the same drive tree and reprices the full visit. Deduplication for equivalent meters uses location, payment zone, total and direction. Paid order uses whole-stay cents, then raw road distance and stable IDs. Nearest order uses raw distance and IDs. Global best values and counts precede slicing. The uncapped method is for offline validation only.
8. The engine detaches mutable pricing fields, evaluates cheaper later starts for visible paid rows, follows predecessor pointers, adds gaps and warnings, then returns JSON. Coordinates stay latitude first. Only the displayed drive rounds to 0.001 km. All availability stays unknown.
9. The UI rejects older response generations, updates the coral pin, chooses a group, renders prices and focuses the selected route. White and blue strokes trace the returned path. Dotted connectors show unmodeled gaps. Selecting a card or marker updates the route using its group index and station identity.

## Why the shortest-path optimization works here

An arrival state is the junction and incoming segment. For a non-loop segment this determines direction and prior node. A partial origin seeds permitted heads using the remaining segment length. Starting at a junction also seeds a neutral state at zero. The minimum heap pops nondecreasing distances and ignores obsolete keys. Nonnegative weights justify discarding states already beyond the radius.

The **first legal** popped arrival for a particular outgoing arc minimizes cost to enter that arc. Banned arrivals never claim it. Once entered, every future via-node decision depends only on that arc and the next node. Later legal arrivals cannot improve this same continuation. The approaches table therefore keeps the optimum entry cost and predecessor for each outgoing arc. The costs table still distinguishes different incoming edges. The cheapest arrival at a node can be used without another turn only when the destination lies exactly at that node.

A destination inside an edge requires the correct permitted approach plus its partial length. The direct same-edge alternative is tested separately for allowed direction. The lower-cost route wins and the radius is checked again. An approach can be in range even when the far end of its edge is outside the budget. Paths follow parent states back to the start. Memory scales with reached directed states and arcs. Time depends on heap operations, reached junction transitions, candidate count and priced products. The proof would fail for multi-edge sequence restrictions or time-dependent costs without more history in each state.

## December 23 changes

The search layer keeps export rows in `locations` and uses `route_sites` for map points and named facility lookups. Two coordinates have an access note. Six confirmed garage approaches require an exact street within the existing 80 m limit. A named Seymour Street frontage may match that street's trunk segments. Anonymous pins still exclude trunk roads. See [the route review](PRICING_AND_ROUTES.md).

The public quote wrapper masks short payments using unrounded cent-minutes. Conflicts and masked prices can be requested through the separate distance-ordered `check_price` group. All quoted totals, timing suggestions and global best values originate in the same path for bounded and unbounded searches. The short-stay banner changes a request only when the user accepts it.

## Pricing boundaries

Raw meter calculations prorate charged minutes, split at 09:00, 18:00, 22:00 and midnight, then round the cumulative cent-minute total half up. A zero requires an explicit valid waiver. Paid limits apply to the corresponding paid periods, with a conservative first-paid-limit check across charged bands. This model cannot infer a universal stay entitlement from a fee schedule.

Facilities intersect applicable windows across the previous, current and following day. Gate checks are separate. Started intervals, first plus additional units, offered durations, bounded day prices, flats, early arrivals and supported passes are compared where available. A bare ceiling creates no price. More specific day and clock windows take priority. Conflicting equally specific prices in a product group fail closed. Redundant ceilings cannot restart identical billing bands. Daily limits with matched reset times are applied against already priced segments. Source evidence for a reset is limited, and the quote warns when the ceiling changes a charge. Equal clocks in ordinary hourly schedules remain unresolved.

Some days and gate descriptions are unspecified. Their estimates carry cautions, which is one reason this build remains supervised. Some pass and tier combinations are unsupported. The engine cannot establish tax-inclusive checkout totals, guaranteed entry or permission. Neither community evidence nor a conditional discount supplies the cheapest general paid price.
