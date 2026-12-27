# Verification report

The original and updated copies were exercised separately on the same local Linux host. The attached archive had no Git metadata. The five legacy test modules and the package file present in the supplied backend/tests directory were left untouched. The original tests passed before the changes and are included in the final result.

## Run from the project root

```sh
python3 -m unittest discover -s backend/tests -v
python3 ParkIO_Cleaned_Data/06_Documentation/validate.py
python3 -m qa.venues
python3 -m backend
```

Use [the map](http://127.0.0.1:8000/) and try [the walkthrough](README.md). Stop the server with Control+C. Optional checks follow. Keep new outputs outside `verification`. The six baseline JSON files are regression fixtures.

| Suite | Passed | Failed | Skipped | Evidence |
| --- | ---: | ---: | ---: | --- |
| Original Python suite before changes | 103 | 0 | 0 | [Original log](verification/before/tests.log) |
| Final Python suite, including the original 103 and 33 new tests | 136 | 0 | 0 | [Final log](verification/after/tests.log) |
| Data validator before and after | 299 each | 0 | 0 | [Before](verification/before/validation.csv) and [after](verification/after/validation.csv) are byte-identical |
| WebKitGTK assertions across journeys A–F and additional states | 73 | 0 | 0 | [Named checks](verification/after/journeys.json) |
| Independent fee and eligibility checks | 11,282 | 0 | 0 | [Compressed detail](verification/after/PRICING_VALIDATION.csv.gz) |
| Short payments, meter cases | 69,550 | 0 | 0 | [Meter results](verification/after/meter_checks.csv.gz) |
| Short stays, facility cases | 28,469 | 0 | 0 | [Facility results](verification/after/lot_checks.csv.gz) and [summary](verification/after/short_stays.json) |
| Detailed view price and distance ranking | 108 | 0 | 0 | [Reference comparison](verification/after/ranking.csv) |
| Distinct-way turn restrictions | 18 | 0 | 0 | [Cases](verification/after/turn_routes.csv) |
| Directed road pairs, plus radius checks | 865,620 and 137,400 | 0 | 0 | [Independent route summary](verification/after/all_routes.json) |
| OCR transport and typeset text smoke | 1 smoke | 0 | 0 | [Tesseract output](verification/after/ocr.log) |

The suites have overlapping inputs. Do not add these counts as independent user journeys. Withheld amounts and rejected pins can be correct outcomes. Eleven of 1,250 requested probe pins were rejected during endpoint construction. The solver compared 1,260 distinct origins including other probes with 687 distinct network targets at a 12 km cutoff. Maximum solver difference was below 0.000001 m. This checks the supplied graph.

[Reconciliation before](verification/before/reconcile.json) and [after](verification/after/reconcile.json) matched exactly. SQLite integrity and foreign-key checks passed. Common fields in 22 CSV/table pairs covering 10,585 rows agreed after numeric, Boolean and null normalization. CSV location fields, JSON IDs, GeoJSON coordinates and cleaned pins reconciled. Original duplicates remain traceable. A separate WGS84 geodesic recomputation found maximum deviations of 0.000120 m for 4,396 pin comparisons and 0.000374 m for both 2,788 drive and 2,091 walk path lengths. The 697 absent walks were retained as unavailable. Field accuracy is unmeasured.

## Timings and trade-offs

All times are milliseconds. Values are **median / nearest-rank p95** unless stated. Measurements use the old compact page and new planner page from separate local server processes. The planner does more work and returns more data. No external API or network latency enters the results.

| Operation | Samples per build | Original | Updated |
| --- | ---: | ---: | ---: |
| Same local HTTP request and JSON decode | 24 | 154.97 / 185.34 | 39.76 / 44.39 |
| Changed date and time, rotating three venues | 21 | 172.00 / 203.24 | 60.41 / 126.31 |
| Navigation until first parking card in DOM | 10 | 229 / 535 | 149 / 511 |
| Toggle Under $10 | 20 | Unavailable | 61 / 73 |
| Alternate value and nearest | 20 | Unavailable | 62.5 / 70 |
| Select next marker through its handler | 20 | Unavailable | 11 / 16 |
| Engine initialization including metadata, single run | 1 | 829.00 | 803.33 |
| First in-process search, single run | 1 | 169.20 | 228.22 |
| Five rotating destinations, in process | 75 | 180.28 / 218.29 | 184.72 / 261.39 |
| Peak resident memory after 75, MiB | 1 run | 116.70 | 181.84 |

The HTTP tests follow six warmup and contract captures, including a Rogers Arena query at 10 AM on December 28, two hours and 1.5 km. Browser timing is from navigation start until the script observes a card, with ten reloads and a running server. At ten samples p95 is the slowest observation. An earlier development run measured 135 / 578 ms, so avoid inferring a tail improvement. Interaction timings run until a browser animation frame with search complete. They exclude hardware input latency. No comparable original handler timings or mobile frame-rate series were captured.

The five-place loop uses more origins than the three-tree cache can hold. It had one drive cache hit and 75 misses including the first request. Peak memory plateaued after the first 25 calls in this run. This short run cannot exclude a long-lived leak. The larger planner response and cache do have costs. See [before](verification/before/measure.json), [after](verification/after/measure.json), [engine before](verification/before/profile.json) and [engine after](verification/after/profile.json).

CPython 3.12.16 line monitoring observed [2,675 of 2,789](verification/before/lines.json) unique compiled line starts before and [3,324 of 3,453](verification/after/lines.json) after, or 95.91% and 96.26%. The denominator uses `dis.findlinestarts` for top-level backend Python modules and their nested code. It includes the entry point, excludes research tools, tests and JavaScript, and differs from branch coverage.

## How to reproduce optional checks

```sh
python3 qa/line_checks.py
python3 qa/profile_engine.py planner
for file in backend/static/*.js; do node --check "$file"; done
python3 -m qa.ocr
```

Line monitoring needs CPython 3.12. The memory probe uses a Unix process resource counter. JavaScript syntax passed on Node 24.24.0. OCR smoke uses ImageMagick's convert, DejaVu Sans Bold and Tesseract English. The one optional low-quality OCR unit test skips on machines without Tesseract. The core app and the other unit tests require no optional tools.

Run the independent data and numerical checks in a separate environment with PyProj and the archived scientific dependencies from [audit/requirements.txt](audit/requirements.txt).

```sh
python3 -m venv .venv
source .venv/bin/activate
python3 -m pip install -r audit/requirements.txt
mkdir -p ../parkio-numerical
python3 -m qa.reconcile
python3 audit/scripts/prices.py ../parkio-numerical
python3 audit/scripts/short_stays.py ../parkio-numerical
python3 audit/scripts/rank.py ../parkio-numerical
python3 audit/scripts/target_turns.py ../parkio-numerical
python3 audit/scripts/all_routes.py ../parkio-numerical/network
```

Here the system scientific interpreter provided PyProj 3.7.1 and SciPy 1.15.3. Shapely was unavailable. For the turn and route commands, a disposable copy deferred the unused polygon import in spatial.py until its polygon audit runs. The solver, comparison logic, tolerance, assertions and archived files were unchanged. Archived Playwright scripts are for previous layouts and were not used as evidence of current UI behaviour.

For the current browser harness use a dedicated Linux X11 test session with GTK 3, WebKitGTK 4.1, XTest, curl, a software renderer and a display large enough for 1920 × 1080. The display wrapper can also start a configured Xorg dummy server when no DISPLAY exists. Use a test session because pointer automation moves the X11 pointer. The test uses port 8061 and a temporary browser profile.

```sh
bash qa/serve.sh . bash qa/display.sh python3 qa/journeys.py http://127.0.0.1:8061/ ../parkio-browser
bash qa/serve.sh . bash qa/display.sh python3 qa/measure.py http://127.0.0.1:8061 ../parkio-timings planner
```

To measure a clean baseline use the original extracted folder as the first argument of serve.sh, a new output folder and `compact` as the last argument of measure.py. Run line_checks.py and profile_engine.py by absolute path from the original working directory for baseline measurements.

## Regression checklist and gaps

| Workflow | Original evidence | Updated evidence |
| --- | --- | --- |
| Run, flags and API | Default and alternate port, 103 tests, six fixed compact responses | Same entry point, CLI fallback and method tests. All six responses match excluding computation time. |
| Venue, street address, intersection, suggestions and pin | Original address, snap and walking tests, baseline cards | Seven venue points and ambiguous wing choice, suggestion keyboard selection, pin drag, blank map click and wheel zoom |
| Current location | No geolocation control found in this archive | Simulated granted and denied responses, exclusion from sharing and recents |
| Arrival, duration, radius, event, original sorts | Six captured requests plus detailed and compact tests | Same controls and contracts, interval and boundary cases, manual event, filtered and paged responses |
| Prices, meters, lots, waivers, discounts, later starts | Original fixtures and checks for minimums, capped charges and pricing periods | Same tests plus numerical checks, 9:58 PM waiver, variable chart and restrictions on later arrivals |
| Recommendations and card details | Compact nearest default and detailed best groups | Whole-set scoring, ties, outliers, unknowns, missing data, one and zero results, $14 fixture withdrawn on conflict, visible charge breakdown |
| Walk, drive and route overlay | Original graph and path tests and original screenshots | Path checks, direction controls, missing path fallback, provider URL structure and driver origin separation |
| Community and Reddit | Original attributed tips tests | Community Tips with Reddit link, review and expiry checks. Leads remain outside ranking. |
| Data and attribution | Existing licences, source files and validation | Same underlying data and map credit links. Usage rights require separate review. |

Pre-existing limitations included capped compact results, missing mobile price labels at narrow widths and static time assumptions. During development, a new boundary test exposed a one-step km round-trip error. A browser also rendered winter timer labels one hour behind the server. Inclusive radius handling and server-supplied zone rules corrected those issues. Invalid storage, notification refusal, server rejection and delayed responses were exercised. No unresolved failing check remains in the executed suites.

The UI tests used Linux WebKitGTK with real X11 pointer actions plus DOM-driven actions and simulated failure, GPS, notification and time states. Tested widths were 320, 375, 390, 430, 768, 1024, 1280, 1440 and 1920 CSS pixels, plus 844 × 390 landscape and 150% zoom. The initial browser environment lacked Chromium and the Playwright download failed. Desktop Safari, Chrome, physical phones, native touch, a real trackpad, screen readers, OS alert delivery, street photography and provider handoff were not tested. The screen and accessibility checks do not certify WCAG compliance. No availability model was fitted. Tests of the offline evaluator cover intake, exclusions, time splits, readiness, abstention and metric arithmetic only.
