# ParkIO UI redesign

**December 30, 2026 · Downtown Vancouver · Local review build**

ParkIO now shows the recommended address, full-stay estimate, walking time, distance and directions together. In the fixed Rogers Arena example, the first result is **605 Expo Boulevard, $2.00, 3 minutes and 161 m**. The closest comparable meter is **$5.00, 1 minute and 69 m**. Walking two more minutes saves $3 on the regular estimate. The card flags event pricing.

## Run in VS Code

1. Extract `ParkIO-UI-Redesign.zip`. In VS Code choose **File → Open Folder** and open **ParkIO**, the directory containing `backend` and `ParkIO_Cleaned_Data`.
2. Use Python 3.12 with the America/Vancouver time zone available. Choose **Terminal → Run Task → ParkIO – Start local server**, or choose **Terminal → New Terminal** and run the following on macOS or Linux.

```sh
python3 --version
python3 -m backend
```

3. On Windows with the Python launcher, use `py -m backend`. Open [http://127.0.0.1:8000/](http://127.0.0.1:8000/). Keep the terminal open. Stop the server with Control+C. If the port is occupied, run `python3 -m backend --port 8080` and open [port 8080](http://127.0.0.1:8080/).
4. For the example above, enter **Rogers Arena**, December 28, 2026 at 10 AM Vancouver time, two hours, 1.5 km, Best Value, Balanced, no filters or event override. The app normally starts at the current local time, so the first price can differ.

No npm install, build step, API key or database migration is required. The core service, search, local map and route calculation work without Internet access. Optional photo text extraction uses an existing local Tesseract installation. Opening external directions or sources requires a connection.

## What changed

| Area | Driver experience |
| --- | --- |
| Find parking | Search suggestions, recent and saved destinations, location access, arrival editing, duration and sorting. The result count represents grouped listings. |
| Results | Ranked cards show the full estimate, walking time, distance, type, price comparison and warnings. A selected marker and card stay linked. Details disclose charges, access, restrictions and sources. Show more appends records. |
| Map | Light and dark local maps, price markers with coordinate dots, a price layer, street labels, recenter, fit, zoom and sidebar controls. A dashed emerald walk and solid blue drive retain dotted endpoint gaps. |
| Phones | Three sheet positions, drag and keyboard controls, sideways comparison, safe-area spacing and a four-item bottom bar. A short landscape screen can display a card beside the map. |
| Filters | Desktop drawer and mobile dialog with price and walking presets, exact limits, radius, drive or walk basis, type, clearance, payment, event checks and preference controls. Individual applied filters are removable. |
| Saved and My Parking | Parking bookmarks, favourite destinations and recent searches have separate sections. The session view displays the real countdown, expiry, estimate status, notes, stall, return directions and end controls. |
| Reliability | Native dialogs, focus indicators, reduced motion, accessible labels, skeletons, empty results, retry actions, cancellation of superseded searches, on-demand details and a cheaper map backdrop. |

The original local API, databases, search engine, restrictions, ranking, routing, event rules and machine-learning safeguards are unchanged. Retained workflows include private-site filtering, shared trips, arrival comparisons, local timers, browser reminders, parked-car return, completed history, community tips, local reports and parking-sign checks.

## Verification

| Suite | Outcome |
| --- | --- |
| Original Python suite before editing | 163 passed, 2 failed, 0 skipped |
| Same suite after the UI changes | 163 passed, the same 2 failed, 0 skipped |
| Final Python suite | 166 passed, 0 failed, 0 skipped |
| Browser | 86 journey assertions and 124 layout groups passed. The 11 requested sizes were tested in both themes. A separate zoom check ran at 150%. |
| Complete search responses | 16 of 16 matched after excluding calculation time. The comparisons cover six compact and ten planner requests. |
| Dataset | 299 checks passed on each version. Cross-format reconciliation matched for 1,170 locations, 5,481 tariffs and 10,585 rows across 22 CSV/table pairs. |
| Independent estimates | 11,282 pricing checks, 108 ranking checks, 69,550 meter stays and 28,469 facility stays passed on each version. |
| Independent routing | 18 turn cases, 865,620 ordered pairs and 137,400 radius checks passed on each version. Maximum numerical difference was below 0.000001 m on the supplied graph. |
| Other | Seven venue coordinates, the Convention Centre ambiguity check and a controlled OCR smoke passed on both versions. |

**Baseline corrections.** One test expected Custom normalisation under the current Balanced policy. The original checks now run under Custom and a new assertion covers Balanced. Another expected historical community tips. The six expected tip arrays came from the unmodified upload. All other fixture comparisons remain in place. The original browser script stopped after 20 passing checks at an obsolete paging expectation. It now verifies append behaviour, unique IDs, sequential rank and marker count. No runtime Python file was edited.

**Representative planner comparisons.** All use December 28, 2026 at 10 AM Vancouver time, a two-hour stay, a 1.5 km radius and Balanced ranking unless specified. These are estimates for the bundled snapshot.

| Input | Grouped results | First result, unchanged | Estimated walk |
| --- | ---: | --- | ---: |
| Rogers Arena | 249 | 605 Expo Boulevard · $2.00 | 3 min |
| BC Place | 274 | 605 Expo Boulevard · $2.00 | 4 min |
| BC Place with Event parking | 271 | 815 Cambie Street · $3.00 | 9 min |
| 605 Expo Boulevard as destination | 273 | 815 Cambie Street · $3.00 | 9 min |
| Rogers Arena, private sites | 8 | 770 Pacific Boulevard · $5.60 | 5 min |
| Rogers Arena at 10 PM | 210 | 600 block of Expo Boulevard · $0.00 | 1 min |

The detailed record in `TESTING.md` links to the named checks and numerical summaries under `verification/ui/`. The optional route audit ran from temporary copies with the missing Shapely import moved into an unused polygon helper. Eleven probe pins were rejected during route setup. These results establish agreement with the stored network and pricing rules. They do not establish real-world vacancy or permission to park.

## Measured performance

Local loopback, CPython 3.12.16 and Linux WebKitGTK. Each cell shows median / 95th percentile in milliseconds. The initial-card interval ends when a result article is present. Interaction measurements end at a browser frame after the request control is enabled.

| Operation | Samples per version | Supplied | Redesigned |
| --- | ---: | ---: | ---: |
| First result cards | 10 | 1,964 / 2,512 | 565 / 913 |
| Apply or remove Under $10 | 20 | 104.5 / 136 | 121 / 155 |
| Change sort | 20 | 105 / 122 | 106 / 144 |
| Change selection | 20 | 11 / 21 | 17 / 25 |
| Repeated HTTP search | 24 | 88.26 / 118.10 | 73.17 / 89.45 |
| Varied HTTP search | 21 | 160.74 / 299.80 | 124.78 / 223.78 |

First cards appeared sooner in this run. The filter benchmark now opens the drawer, toggles a preset and submits it. The old benchmark clicked a visible chip. Selection and sorting also took slightly longer. These are small samples on one host. The backend was unchanged, so HTTP differences reflect run conditions and cache effects. This benchmark does not measure cold-device performance or time spent deciding which control to use.

## Handoff

- **Full project** — `ParkIO-UI-Redesign.zip` includes the supplied source, databases, assets and documentation. It already includes the patch.
- **Patch** — `ParkIO-UI-Redesign.patch` is relative to the supplied archive. From the root of a matching clean Git checkout, put the patch in the parent directory and run the commands below. If the check fails, compare the local branch with the supplied archive before applying anything. No GitHub branch was changed.
- **Screenshots** — Extract `ParkIO-UI-Screenshots.zip` and open `index.html`. It pairs 24 before and after views. The size panel opens 22 more PNGs. Captures use isolated profiles. The session clock uses capture time and local test entries.

```sh
git status --short
git apply --check ../ParkIO-UI-Redesign.patch
git apply ../ParkIO-UI-Redesign.patch
python3 -m unittest discover -s backend/tests -v
python3 -m qa.search_contracts
```

### File inventory

| Status | Files |
| --- | --- |
| Updated frontend under `backend/static/` | `index.html`, `style.css`, `planner.css`, `app.js`, `controls.js`, `map.js`, `personal.js`, `tools.js` |
| Updated tests and measurement | `backend/tests/test_planner.py`, `backend/tests/test_protection.py`, `qa/journeys.py`, `qa/measure.py` |
| Updated documentation | `README.md`, `CHANGELOG.md`, `PROJECT_STATUS.md`, `TESTING.md`, `ARCHITECTURE.md` |
| Added guides and tasks | `UI_DESIGN_SYSTEM.md`, `UI_REDESIGN_REPORT.md`, `.vscode/tasks.json` |
| Added verification code and fixture | `qa/screens.py`, `qa/responsive.py`, `qa/search_contracts.py`, `backend/tests/fixtures/compact_tips.json` |
| Added evidence under `verification/ui/` | `baseline.txt`, `tests.txt`, `journeys.json`, `responsive.json`, `performance.json`, `searches.txt`, `lines.json`, `validation.csv`, `reconcile.json`, `numerical.txt`, `short_stays.json`, `all_routes.json` |

**Dependencies added** — None. Existing optional audit and browser tools remain separate from the runtime.

## Limits before public use

The archive contains Downtown Vancouver data dated December 21, 2026. It has no Calgary data, city selector or AI chatbot. No unsupported controls were added. There is no live availability, real-time traffic, live event feed, parking payment or automatic extension. Check signs, access conditions, event charges and taxes. Local reminders depend on an open page and browser permissions.

Browser checks used WebKitGTK on Linux at simulated viewport sizes. Native iOS and Android keyboards, physical-device GPS, actual notification delivery, external navigation apps, screen-reader behaviour, other browser engines and full WCAG conformance remain unverified. The optional OCR check used typeset text. It cannot validate arbitrary photographs. The service is intended for local supervised use.
