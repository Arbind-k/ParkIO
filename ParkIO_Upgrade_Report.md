# ParkIO upgrade report

**Downtown Vancouver · December 26, 2026 · Jason Gill and Arbind Khaira**

Ready for a supervised local demo. The app now compares the whole eligible set before paging. At Rogers Arena, the recommended regular stay costs **$2 instead of $5 for two extra minutes of estimated walking**. The original list already had the $2 option in third place. Best Value brings it to the top and explains the trade-off.

The export supplies no confirmed occupancy outcomes. ParkIO shows availability as unavailable and never substitutes an invented probability. Prices, access and walks remain estimates. All 1,170 source records restrict public quotes. Resolve licensing, rate and access questions before a public launch.

## Start on macOS

Download **ParkIO_Upgrade.zip** to Downloads. Extract it into a new location, keeping any existing ParkIO project separate. In VS Code choose **File → Open Folder** and select the extracted **ParkIO** folder, then choose **Terminal → New Terminal**. With a fresh extraction directly in Downloads, run the following.

```sh
cd "$HOME/Downloads/ParkIO"
python3 --version
python3 -c "from zoneinfo import ZoneInfo; print(ZoneInfo('America/Vancouver'))"
python3 -m backend
```

Open [ParkIO on this computer](http://127.0.0.1:8000/). Leave the terminal open. Stop with Control+C. If the port is occupied, use `python3 -m backend --port 8080` and [open port 8080](http://127.0.0.1:8080/). Tested with Python 3.12. No paid API, Python package installation, database setup, browser extension, account or model is required for normal use.

## Before and after

The original and updated versions used the same supplied parking export and street network. Local measurements compare the compact and planner UI requests. Timing pairs are median and 95th percentile, in milliseconds. See TESTING.md for exact test commands and sampling limits.

| Measure | Supplied build | Updated build |
| --- | --- | --- |
| Repeated HTTP search, 24 runs | 154.97 / 185.34 | 39.76 / 44.39 |
| Different times at three venues, 21 runs | 172.00 / 203.24 | 60.41 / 126.31 |
| Navigation to first result card, 10 runs | 229 / 535 | 149 / 511 |
| First uncached engine search, one run | 169.20 | 228.22 |
| Five rotating origins, 75 engine searches | 180.28 / 218.29 | 184.72 / 261.39 |
| Peak process memory in that run | 116.70 MiB | 181.84 MiB |
| First result in fixed Rogers Arena example | $5.00 and 1 min estimated walk | $2.00 and 3 min estimated walk |
| Visible options for that trip | 5, with no full count | Page 1 shows 8 of 249 grouped stops, including 216 comparable estimates across all pages |
| Dedicated additional filter criteria beyond existing trip, event and sort controls | 0 | 8 criteria and 9 quick presets |
| Python tests and observed runtime line starts | 103 passed, 95.91% | 136 passed, 96.26% |
| Data checks and discrepancies across shared fields | 299 passed, zero discrepancies | 299 passed, zero discrepancies |
| Billing regression | Legacy arithmetic suite passed | Same suite plus 11,282 independent checks and 98,019 short-stay cases with zero failures |
| Maximum path recomputation discrepancy | 0.000374 m on sampled paths | Unchanged, with 865,620 directed comparisons and 137,400 radius probes passing |
| Mobile usability | Static list and map, prices lost on narrow markers | Three sheet heights, visible mobile prices and 10 viewport checks including landscape |

The example uses December 28, 2026 at 10 AM, two hours, 1.5 km, ordinary rates, no driver origin or extra filters. The planner screened 455 records before address grouping. It identified 605 Expo Boulevard as Best Value and Cheapest, and the 600 block of Expo Boulevard as Closest. This illustrates a trade-off. Actual driver savings and parking success have no measured baseline.

Repeated local search median decreased about 74%. A three-entry route cache helps repeated searches. Cycling through five origins exceeds that cache and costs more time and memory. Twenty interactions each measured **61 / 73 ms** for a filter change, **62.5 / 70 ms** for sorting and **11 / 16 ms** for selection. The original build lacks directly comparable instrumentation. These measurements exclude mobile hardware input latency and external navigation. The data checks assess internal agreement. Current operator charges, actual walking accessibility and garage access were not field-tested.

## Feature completion

Each row names the verification available in this delivery. An implemented feature can still depend on source quality, device support or optional setup.

| Feature | Status | Verification | Limitations |
| --- | --- | --- | --- |
| Existing code, startup, assets and data | Implemented and verified | 103 original tests pass. Six fixed compact responses match excluding elapsed time | Supplied ZIP lacks Git history |
| Destination, address, intersection and autocomplete | Implemented and verified | Local search tests, keyboard selection and seven venue points | Convention Centre requires East or West. Local lookup can miss addresses. |
| Map click, pin drag, zoom, pan and fit | Implemented and verified | Pointer actions, wheel zoom and preserved manual view | Unverified frontage and dense clusters can require list selection |
| GPS destination and separate driving origin | Implemented but not fully verified | Simulated granted and denied location, private sharing guard and separate route test | Device GPS and permission UI untested |
| Arrival, duration, radius, event switch and existing sorts | Implemented and verified | Frozen responses, alternate sort, clock and exact-boundary tests | 2026–27 and 1–1,440 minutes |
| Best Value, Cheapest, Closest and grouped awards | Implemented and verified | All-candidate test at limit one, ties, missing values, outlier and empty set | Closest uses straight-line distance |
| Preferences and explainable savings | Implemented and verified | Presets, custom persistence, $19 versus $5 fixture and mid-stay exclusion | Driving uses mapped metres only when separately supplied |
| Free parking and total budget | Implemented and verified | Under versus inclusive limit, zero waiver, unknown minimum and combined filters | No unrestricted free-space claim. Extra tax prevents budget matches. |
| Maximum walk time and distance | Implemented and verified | Presets, metre boundary and missing-route rejection | Street proxy at 80 m/min |
| Street, lots, named parkades, public parking on private sites | Implemented and verified | Evidence filters and private-site reload | Property evidence cannot establish individual title |
| Vehicle height, 24/7, priced-only and card meters | Implemented and verified | Metric and feet/inches checks, explicit source fields | Unknown or ambiguous clearance is excluded |
| Surface, underground, covered, EV, connector, accessible and oversized vehicle matching | Requires external data | Reviewed ordinary inventory and special access records | Unsupported switches hidden. Weight and vehicle notes still require review. |
| Simultaneous filters, removal, clearing and no-match guidance | Implemented and verified | Budget plus walk, single removal, clear all and zero results | Unsupported metadata fails closed |
| Hourly, partial, caps, holidays, midnight, early bird and event pricing | Implemented and verified | Original tests, fee oracle and short-stay sweeps | Missing fees, contradictory rates and operator exceptions require confirmation |
| Multi-day stays over 24 hours | Requires external data | Examined longer products, overnight access and schedule limits | Unsupported visits are rejected |
| Time zone and whole-stay restrictions | Implemented and verified | Invalid, repeated, skipped and overnight periods, overlapping closure and gate tests | Snapshot-specific schedules. Unverified temporary restrictions require checking. |
| Charges, warnings, source and verification dates | Implemented and verified | Expanded card, charge amounts and audit of missing dates | 250 missing individual verification dates |
| Desktop sidebar, result cards, counts and paging | Implemented and verified | Collapse, expansion, page synchronization and focused listing lookup | Groups repeat addresses and keeps distinct winners |
| Price markers, collision handling and routes | Implemented and verified | Actual screenshots and marker-to-card action | Crowded labels can become dots. Dotted gaps are approximate. |
| Mobile map, sheet, quick filters and trip controls | Implemented but not fully verified | 320–1,920 px, landscape, 150% zoom, sheet steps and drag | No physical phones or native multitouch |
| Internal directions and return walk | Implemented and verified | Mapped path, missing route fallback and saved car | No turn-by-turn guidance or traffic times |
| Apple Maps, Google Maps and Waze | Implemented but not fully verified | Five HTTPS links, origin and destination handling | External app launch and actual entrance require device checks |
| Alternate arrivals and interactive chart | Implemented and verified | Real varying totals, manual start change, waiver, future and event rechecks | Same stay and site. Unsupported prices appear as dashes. |
| Save, find, edit, delete and end parking | Implemented and verified | Check-in, reload, finding car, changed duration and one-time completion | Saves selected listing coordinates. User enters level and stall. |
| Countdown and reminders | Implemented but not fully verified | Absolute expiry, simulated wake, in-app alert and notification denial | Keep page open. No reliable background delivery. |
| Spending, monthly history, averages and savings | Implemented but not fully verified | Actual and estimated amounts separated, completion and refresh deduplication | No longitudinal user data. Positive differences use check-in estimate. |
| Favourites, recents and share links | Implemented and verified | Save, reload, restore, malformed URL and GPS exclusion | Recipient needs compatible local origin. Review manually selected pins. |
| Community Tips and Reddit attribution | Implemented and verified | Original tests and browser source link check | Stored leads, no live feed |
| Ten structured report categories, expiry and review | Implemented and verified | Duplicate prevention, unverified state, expiry, removal and review | Browser-local only. Client-side limits are easy to bypass. |
| Public report synchronization and moderation | Requires external service | No upload or database overwrite path | Needs authenticated service and moderation policy |
| Affordability map and area summaries | Implemented and verified | Whole-set price samples, real listing click and legend | Describes sampled prices only |
| Optional sourced events and overrides | Implemented and verified | Venue lookup, event-specific hold, closure and missing-file recovery | Supply a verified local calendar. No bundled live events. |
| Live calendar and traffic | Requires external service | Manual mode and route lengths operate offline | No authorized feed or traffic integration |
| Sign text review and optional photo OCR | Partially implemented | Typed time overlap, blank image, disabled route and controlled Tesseract text | Complex arrows, exceptions, stacked signs and real photos require human review |
| Light, dark and system themes | Implemented and verified | Theme persistence and rendered dark map | Device-specific native controls may differ |
| Occupancy audit, intake and historical partitions | Infrastructure completed | No outcomes found. Invalid, duplicate, conflicting and late records tested. | Historical rates and capacity cannot label availability. |
| Offline models, evaluation and monitoring | Infrastructure completed | Readiness, abstention and metrics checks, training code isolated | No fitting, live inference or production accuracy claim |
| Availability probabilities and Most Likely Available | Requires external data | Null returned in API and omitted from scores | Needs verified observations, prospective evaluation and calibration |
| Error states, retry, request cancellation and local storage failures | Implemented and verified | Forced outage, delayed older search, invalid settings and denied location | Remote provider reliability is outside ParkIO |
| Accessibility and keyboard path | Implemented but not fully verified | List-first workflow, keyboard suggestions, focus styles, labels, status text, reduced motion and zoom | No formal WCAG or screen-reader certification |
| Defensive HTTP handling and privacy | Implemented and verified | Method, payload, malformed input, URL, loopback OCR and storage checks | Unauthenticated local server. No public deployment review. |
| Performance and resource limits | Implemented and verified | Repeated and rotating workloads, process memory and browser measurements | Higher cold cost. No long-running load test. |
| Documentation, regression protection and branch transfer | Implemented and verified | Guide, API, rules, tests, data, privacy, reports and guarded transfer | No remote push, merge or deployment |

## Testing and screenshots

The supplied build passed **103 of 103** tests. The final suite passed **136 of 136**, with zero failures or skips on this host. **73 WebKitGTK assertions** passed across standard, budget, free, session, mobile and recovery journeys. The independent price, ranking and turn checks passed. After extracting the upgrade to a clean directory, all three API views, 136 Python tests, 73 browser checks and the 299-check validator passed again. The original 74 export files, 31 legacy data files, 124 audit files and two map assets matched their supplied hashes. See TESTING.md and verification/ for logs, methodology, tools and exclusions.

Development checks caught a floating-point boundary mismatch and a one-hour discrepancy between WebKit and the server. The updated logic preserves an inclusive radius and formats timer labels with the server's zone rules. Failed Chromium installation prevented Chrome testing here. WebKitGTK screenshots use an emulated desktop or resized viewport. Physical devices, Safari, Chrome, native alerts, real sign photos and field access remain unverified.

The repository contains original desktop and mobile captures in `verification/before/`. Updated views in `verification/after/` include desktop.png, filters.png, price-markers.png, expanded-card.png, directions.png, mobile.png, session.png, dark.png, price-map.png and arrival-chart.png. All were captured from the running app. The sample session uses test-only details.

## GitHub handoff for Jason and Arbind

The supplied source is an archive. In a disposable local Git test, the transfer copied 107 paths and passed the staged whitespace check. It refused an incorrect branch, uncommitted edits and a divergent baseline. Keep the existing VS Code project intact and transfer changes to a fresh clone of [Arbind-k/ParkIO](https://github.com/Arbind-k/ParkIO) to retain the real history. The remote state was not inspected. These commands assume main is the review base, an unused ParkIO-review directory, the extracted package in Downloads and permission to push a feature branch.

**1. Inspect the repository and branch names.** Run in a new VS Code terminal on macOS.

```sh
cd "$HOME/Downloads"
git clone https://github.com/Arbind-k/ParkIO.git ParkIO-review
cd ParkIO-review
git status --short --branch
git branch -a --list '*feature/parkio-intelligence-upgrade'
git log -1 --oneline
```

If the feature branch already exists, inspect its work with the other contributor before proceeding. Use the following block only for a new branch. The transfer script checks the clean branch, source package and original file hashes. A mismatch stops copying so newer work can be reconciled. Finder metadata, the temporary Git index and local caches are excluded.

**2. Create the development branch, review the dry run and apply it.**

```sh
git switch -c feature/parkio-intelligence-upgrade origin/main
python3 ../ParkIO/qa/apply_upgrade.py .
python3 ../ParkIO/qa/apply_upgrade.py . --apply
git status --short
git diff --stat
python3 -m unittest discover -s backend/tests -v
python3 ParkIO_Cleaned_Data/06_Documentation/validate.py
python3 -m backend
```

Open the local app and review the example. Stop the server with Control+C. If the transfer or tests stop, resolve the reported issue before staging. The original data, map assets, archived audit and existing test files should show no differences.

**3. Review the staged changes and publish only after both contributors are satisfied.**

```sh
git add -- .gitignore *.md backend qa verification
git diff --cached --check
git diff --cached --stat
git diff --cached -- backend/static/index.html backend/search.py backend/planner.py backend/ranking.py
git status --short
git commit -m "feat: add explainable parking comparisons, responsive map and local sessions"
git push -u origin feature/parkio-intelligence-upgrade
```

With the GitHub CLI installed and signed in, create the pull request. Otherwise use [the GitHub comparison page](https://github.com/Arbind-k/ParkIO/compare/main...feature/parkio-intelligence-upgrade?expand=1).

```sh
gh pr create --repo Arbind-k/ParkIO --base main --head feature/parkio-intelligence-upgrade \
  --title "Upgrade ParkIO search, map and parking sessions" \
  --body "Adds the planner view, local sessions, filters and verification evidence. Review ParkIO_Upgrade_Report.md and TESTING.md. Live vacancy predictions remain disabled."
```

Review the PR before merging. No remote operation was performed as part of this delivery. For rollback and optional service configuration, see ARCHITECTURE.md and API_DOCUMENTATION.md.
