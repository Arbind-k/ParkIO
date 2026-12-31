# ParkIO UI verification · December 30, 2026

## Current results

All commands below run from the directory containing `backend`. The latest evidence is in [verification/ui](verification/ui). The older folders named before and after belong to a previous upgrade. Six compact requests in the older before folder remain regression inputs.

| Check | Result | Evidence |
| --- | --- | --- |
| Unmodified Python suite, supplied archive | 163 passed, 2 failed, 0 skipped | [Baseline and rerun](verification/ui/baseline.txt) |
| Same unmodified suite, redesigned frontend | 163 passed, same 2 failed, 0 skipped | [Baseline and rerun](verification/ui/baseline.txt) |
| Corrected Python suite | 166 passed, 0 failed, 0 skipped | [Final test log](verification/ui/tests.txt) and [line monitoring](verification/ui/lines.json) |
| Search contracts | 6 compact and 10 planner responses identical | [Inputs and checksums](qa/search_contracts.py) and [results](verification/ui/searches.txt) |
| Browser journeys | 86 passed | [Named assertions](verification/ui/journeys.json) |
| Layout | 124 groups passed in 22 size and theme combinations | [Groups and empty failure lists](verification/ui/responsive.json) |
| Data | 299 checks passed on each build. Same validator output and reconciliation. | [Validator](verification/ui/validation.csv) and [reconciliation](verification/ui/reconcile.json) |
| Numerical audits on each build | 11,282 pricing cases, 108 ranking checks, 18 turn cases, 69,550 short meter stays and 28,469 short facility stays. Zero failures. | [Audit summary](verification/ui/numerical.txt) and [short stays](verification/ui/short_stays.json) |
| Network solver on each build | 865,620 route pairs and 137,400 radius checks. Zero mismatches. | [Network results](verification/ui/all_routes.json) |
| Venues and optional OCR | 7 named destination coordinates, separate Convention Centre wings and one typeset sign smoke passed on each build | [Inputs and results](verification/ui/numerical.txt) |

These suites overlap. The counts should be read independently. The route audit excluded 11 requested pins during endpoint construction. It tested the bundled network. The facility script reports the existing unlinked target `easy-54`. Missing walks and unknown availability remain explicitly unavailable.

## Resolving baseline failures

1. `Scores.test_ties_partial_data_and_extremes` expected normalised 35/60 cost and 25/60 walk factors while implicitly exercising Balanced. The supplied Balanced policy uses four walking minutes per dollar and reports 4/5 and 1/5 at the first interval. The existing assertions now run explicitly under Custom. A new test checks the default Balanced factors, tie and winner.
2. `Regression.test_six_compact_contracts` compared the current community tips with an older export. A recursive comparison of the six historical responses against the supplied app isolated differences to the tips arrays after removing calculation time. The original fixtures remain intact. [The additional expected tips](backend/tests/fixtures/compact_tips.json) were captured from the supplied app before editing. Every other response field retains its historical comparison.
3. The original browser script stopped after 20 successful assertions because it expected page two to replace eight cards. The supplied app appends ten records to ten. The new assertion checks 20 distinct IDs, rank 11 at the join and matching marker count. Updated selectors use the new dialogs and sheet controls. The wheel test waits for the camera to finish zooming before checking preservation across an event toggle.

The separate contract check hashes complete, key-sorted JSON from the unmodified application using the bundled inputs. Only `calculation_ms` is omitted. If an intentional data update changes a hash, compare the complete responses before updating the baseline. CPython 3.12.16 line monitoring observed 3,547 of 3,678 compiled line starts in runtime backend modules. This metric excludes JavaScript and branch coverage.

## Repeat this review

```sh
python3 -m unittest discover -s backend/tests -v
python3 -m qa.search_contracts
python3 ParkIO_Cleaned_Data/06_Documentation/validate.py
python3 -m qa.venues
python3 qa/line_checks.py
```

The last command uses the CPython 3.12 monitoring API. Optional browser checks use Linux WebKitGTK 4.1, GTK, X11, XTest, Bash and curl. The supplied display helper can create an isolated Xorg display. No browser driver or package installation is required to run ParkIO itself. Choose a writable results folder outside the source tree. Run one server at a time.

```sh
bash qa/serve.sh . bash qa/display.sh python3 qa/journeys.py http://127.0.0.1:8061/ ../parkio-journeys
bash qa/serve.sh . bash qa/display.sh python3 qa/responsive.py ../parkio-layouts
bash qa/serve.sh . bash qa/display.sh python3 qa/screens.py ../parkio-screens
bash qa/serve.sh . bash qa/display.sh python3 qa/measure.py http://127.0.0.1:8061 ../parkio-timing planner
```

The viewport checks cover 320×568, 375×667, 390×844, 430×932, 844×390, 768×1024, 1024×1366, 1280×720, 1440×900, 1920×1080 and 2560×1440 in both themes. They test widths, visible controls, map and pin positioning, dialog access, scrolling and sheet states. The journeys also exercise 150% zoom, pointer input, keyboard suggestions, stored selections, GPS refusal, sharing, failures, retry and superseded queries. Location and notification permission outcomes use controlled browser substitutes. Session form inputs and expiry tests are local test data.

For numerical scripts, use the optional audit requirements and commands in the archived reproduction section below. The host had SciPy and pyproj but lacked Shapely. Temporary copies moved the Shapely import inside the unused polygon helper to run the turn and all-routes scripts. Neither script needed that helper. The repository audit code is unchanged. The price, ranking, routing and short-stay outputs agreed across builds, including decompressed rows. The external map handoffs, live road conditions, device GPS, real mobile keyboards, browser notification delivery, assistive technology and device-specific browser behaviour need separate checks.

[Performance and scope](UI_REDESIGN_REPORT.md) · [Before and after timing data](verification/ui/performance.json)

---

# Archived verification from the previous upgrade

The remaining notes refer to the older release and its original counts. Use the results above for this UI redesign.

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
