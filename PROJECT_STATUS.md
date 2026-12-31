# ParkIO status · December 30, 2026

The redesign is ready for local review. The supplied archive targets Downtown Vancouver and uses a December 21, 2026 data snapshot. The frontend still calls the same local Python service. No runtime dependencies, network services, migrations, tariff changes, remote deployments or GitHub pushes were added.

- The desktop, phone and landscape interfaces now share the same results, selection and trip. The 11 requested viewport sizes passed the layout checks in both themes.
- All 166 final Python tests, 86 browser assertions, 124 viewport check groups, 299 data checks and 16 before/after search comparisons passed. The original suite had two outdated expectations. [Testing notes](TESTING.md) explain the baseline failures and the test changes.
- The local browser benchmark recorded 565 ms median to initial cards. The previous release's timing and test results below use a different baseline. [Read the current measurements](UI_REDESIGN_REPORT.md).
- Live vacancy, automatic payment, new cities and a chat assistant are outside the supplied build. Local reminders depend on an open page. Real-device validation, assistive technology checks and current field verification remain necessary before a public release.

Use the [run instructions](README.md), [UI guide](UI_DESIGN_SYSTEM.md) and [redesign report](UI_REDESIGN_REPORT.md). The entries below document earlier development and have historical counts.

---

# ParkIO upgrade log

Source is the supplied ParkIO-main (2) archive. No Git metadata or prior changeset was provided. A disposable local index on feature/parkio-intelligence-upgrade is used only to compare the supplied files. No remote operations.

1. Baseline verified. All 103 Python tests passed. Loopback startup with defaults and a custom port worked. Six fixed compact API responses, validation checks, timings and WebKitGTK screenshots are in verification/before. Main limitations include rigid 5 + 2 caps, no current-location button in this archive, loss of marker prices on mobile, a fixed post-transition offset and incomplete gate notes. Chromium unavailable here, using WebKitGTK.
2. Next check the full-period restriction guard, route geometry and ranking tests. Keep original export and network unchanged.

3. Foundation verified with 107 tests including six frozen response comparisons. Independent CSV, SQLite, JSON, GeoJSON and route checks are in verification/before/reconcile.json. Added planner opt-in with ranked and paged results, vehicle and price filters, event overrides, per-site alternative arrivals and a bounded route cache. Next run planner and browser journeys.

4. All nine new ranking and planner cases passed including the required price-vs-walk fixture and a mid-stay closure. The interface now uses the planner view, the original canvas and the local search engine. Next validate navigation, saved parking, privacy, breakpoints, failure states and charts in a real rendering engine.

5. 116 unit and integration tests verified. Session check-in, refresh and completion passed in WebKitGTK. Its browser time zone rules were an hour behind the server in December 2026. Added a server-generated zone transition table for timer labels. Next verify the remaining full journeys, optional OCR, observation pipeline and visual states.

6. Browser journeys passed on the isolated WebKitGTK view, including pointer actions, invalid share links, timer wake-up and failed requests. A same-tab URL fragment now forces fresh validation. Added observation validation, chronological partitions, model comparison and an offline-only review gate. No verified occupancy outcomes were found. No estimator has been fitted.

7. Independent drive comparison passed 865,620 ordered pairs and 137,400 boundary probes. Short stay and pricing audits passed. The inclusive radius test identified a one-step floating point round trip. Fixed the test case in the search calculation, leaving the assertion in place. Controlled Tesseract smoke returned the input text. Next complete the final browser suite, packaging and documentation.

8. Final integrated tests passed for all 130 Python tests, 299 validation checks and 69 WebKitGTK assertions. The two reconciliation outputs and validation CSVs match exactly. Local repeated HTTP median changed from 154.97 ms to 40.71 ms. Initial cards median changed from 229 to 135 ms with a slower 95th percentile of 578 ms. Next verify the handoff in a clean extracted directory and document limits.

9. Evidence review added a public-access filter for private sites and verified four additional all-day descriptions. Final browser run passed 73 assertions. Additional CLI, calendar failure, time-zone, private-site and OCR transport cases brought the Python total to 136 passing tests. The final benchmark and memory profile supersede step 8. Proceed with archive and handoff checks.

10. Delivery verified. The clean ZIP extraction launched on the original default port and served detailed, compact and planner responses. Its full suite passed 136 Python tests, 73 browser checks and 299 validation checks. A temporary Git fixture received 107 changed or new paths and passed the staged whitespace and content checks. Wrong branch, modified baseline and uncommitted edits stopped before copying. The ten edits to existing files cover two READMEs, six Python modules, one script and one HTML page. No published repository was changed.

No known failing automated check remains. Hardware and external-service checks in TESTING.md remain open. No live availability, public reporting or live calendar is enabled. The next verification on a target Mac is to run python3 -m unittest discover -s backend/tests -v and check the fixed search on Safari and Chrome. See ParkIO_Upgrade_Report.md for the branch workflow and ROADMAP.md for release conditions.
