# ParkIO backend engineering audit

> **December 22 archive.** For the December 23 build, see [pricing, route results and changes](PRICING_AND_ROUTES.md). New measurements are in `evidence/current`. The following report describes the earlier build.

**Decision on December 22, 2026 · Functional prototype. Keep it in supervised local use.** The corrected build can compare modeled drives and estimated costs on the supplied downtown Vancouver snapshot. A public recommendation still needs a defensible entrance, legal access and applicable terms for the requested stay. No field survey, vacancy feed, live operator check or second independently sourced street network was available.

## What changed for a driver

For Rogers Arena at 10:00 on December 22, a two-hour regular search returns a $2 estimate at Impark 1888. The marker separation is 113.23 m. The blue drive covers 92.23 m, with 55.77 m excluded at the origin and 12.59 m excluded at the parking end. These gaps are geometric offsets. Adding them would invent a path through unverified space. The updated interface shows each measurement and warns about uncertain access. The price changes category under event mode.

| Check | Original | Corrected |
| --- | ---: | ---: |
| Repository unit and HTTP tests passing | 20 of 20 | 56 of 56 |
| Disagreements across 93,157 encoded turn transitions | 18 | 0 |
| Targeted prohibited movements taken in 18 challenge routes | 18 | 0 |
| Independent price or withholding mismatches in 11,282 cases | 4 | 0 |
| Rank and count mismatches in 108 comparisons | 0 | 0 |
| Chromium checks passed | 15 of 17 | 17 of 17 |
| Connection resets across 500 local requests | 11 | 0 |
| Geographic distance mean absolute error on 6,265 comparisons | 2.2223 m | 0.0000169 m |

The geographic figure measures arithmetic on fixed input coordinates. The precision of an operator pin, street assignment or entrance remains unverified. Scores below are engineering assessments, never a probability that a driver can park.

## Repository and evidence

The attached cleaned-data ZIP contains 74 files and no application. The matching prior upload, **ParkIO-main (1).zip**, contains the requested Python backend, assets, map, original tests, legacy exports and an identical cleaned folder. Every extracted cleaned file matched byte for byte. The source archive SHA-256 is `dd5f5025cc921635547139e07ee853b6abfd9020e88e8ee970510723f04746f7`. The separate cleaned archive is `6d575e7d6bfe4db9ca2464ae8f7c5c2e63f32755386b774d5525d8d062a4f8eb`. The smaller guide-only archives were unnecessary. The complete input inventory contains 127 files. The corrected application and source tree contains 128 outside this audit directory. Original export files, licences and graph assets are unchanged. No external application, repository or customer endpoints were exercised.

The browser sends an address or pin and stay parameters to a loopback Python HTTP server. The engine validates Vancouver time, resolves local names, checks coverage, matches a car segment and computes one bounded shortest-path tree. It filters cached parking records, prices the complete visit, ranks results and reconstructs selected paths. [Architecture](ARCHITECTURE.md) maps the dependencies, file responsibilities and remaining assumptions. [Test results](TEST_RESULTS.md) give replay commands and coverage. Evidence is under `evidence/before` and `evidence/after`. The final two large validation tables are one level up in this audit directory.

## Defect register and reproduction

Severity reflects possible impact on a decision. P0 can return a wrong drive, bill or crash. P1 affects eligibility, precision or reliability. P2 affects performance or maintenance. P3 covers documentation. All examples use local Vancouver time.

| ID | Severity | Original behaviour and cause | Change and independent check |
| --- | --- | --- | --- |
| R1 | P0 | The test for a U-turn required a return to the previous node, ignoring bans between different one-way carriageways. At node 3306 a midpoint-to-midpoint drive used 7.30 m against a legal graph minimum of 148.05 m on original weights. The blanket reversal policy also overrode an explicit mandatory reversal in a synthetic junction. | Match the encoded way pair. Distinguish forward movement on a shared way, allow mandated reversals and keep the conservative non-dead-end reversal rule elsewhere. All 18 challenge routes and the entire transition comparison now agree. See `turn_routes.csv` and `turns.csv`. |
| P1 | P0 | Impark 1646 on Dec 22 from 18:00 to 20:00 returned $11. An overlapping $15 day ceiling expired at 19:00 and restarted a lower $5.50 evening ceiling. The 18:45–19:15 bill also doubled from $3.50 to $7. | Coalesce adjoining identical billing rules when only a redundant higher ceiling drops out. The results are $5.50 and $3.50. Check C00005 and C00006. |
| P2 | P0 | EasyPark 90 at 09:00 for 24 hours priced at $104.25 because the engine skipped a named $35.50 daily maximum with identical start and end clocks. Five hours from 10:00 returned $36.25. | Apply a named daily ceiling to covered charges once per listed reset day. Preserve the cap ID and uncapped amounts. Both cases yield $35.50 under the stated assumption. Partial verification of this tariff still calls for an operator check. See C00008–C00011. |
| P3 | P0 | A synthetic conflicting flat tariff fell through to an hourly rate. Equal-priority caps and duration tiers could select a cheaper conflict. A modified a9027 pass expiring at midnight could discount a stay ending the next day. | Withhold ambiguous groups at the same specificity, respect separate duration steps, require full-date pass validity and guard interval lengths. See TariffTests. The pass-expiry case is a controlled mutation. |
| G1 | P1 | Spherical weights were short on all 24,780 segments against WGS84. Early coordinate rounding perturbed very short paths. Boundary vertices were inconsistently accepted. | Local WGS84 curvature, full-precision interpolated points and strict exterior handling. All segment weights and sampled polygon decisions were checked independently. See [geospatial results](GEOSPATIAL_VALIDATION_REPORT.md). |
| G2 | P1 | A False Creek probe could start 160 m away. A facility on W Waterfront Road matched Thurlow at 116 m. Six meter records led to a different or unnamed street. The UI omitted offset amounts. | Use 150 m for general origins, 80 m for parking, a flagged area exception and warnings above 40 m or for suspect matches. Withhold easy-54 and six mismatched meter references. Both gaps are explicit. See `pins.csv` and `snaps.csv`. |
| G3 | P1 | Duplicate civic labels always selected the first point. Two points for 2000 W Georgia Street are over 1 km apart. | Preserve separate candidates for large spreads. Report 409 and alternatives. Show smaller material spreads as cautions. Nine normalized civic labels span over 150 m. |
| T1 | P1 | Invalid offset minutes could normalize silently, nonzero seconds were truncated and a visit ending at 02:00 on March 8 could emit a nonexistent departure. | Require whole minutes and a valid numeric offset. Reject stays touching the missing departure or spanning the jump. Keep UTC input conversion and the supported snapshot interval. |
| S1 | P1 | An edit while an older request was pending let the old result appear under new address text. In-progress drags retained old paths. A station comparison used only the parent ID. | Invalidate on input, invalid filters and drag start. Clear marker hit targets, guard stale suggestions, distinguish station IDs and show the matched points. Chromium delayed-response tests reproduce the edit defect. |
| A1 | P1 | Duplicate JSON fields silently overwrote earlier fields. A malformed Unicode key could trigger a 500. Unsupported verbs used inconsistent status, HTML bodies or missing Allow headers. | Reject duplicates, nonstandard constants and bad strings. Return a stable 400 or 405 for tested methods and check body length. See HTTPRegression. |
| A2 | P1 | At 25 and 50 local clients the original five-entry listen queue coincided with 11 resets. The worker model could create an unrestricted number of active threads. | Backlog 128 with 12 active handlers. The rerun had zero observed errors. Multiple changes and host scheduling prevent attribution to a single cause. |
| D1 | P1 | Blank identifiers, malformed values, duplicate child IDs, missing relations and inconsistent counts lacked comprehensive startup checks. Missing tariff keys could modify a shared default dictionary during search. | Validate ten inputs at load, reconcile the joining keys and freeze the set of rate buckets. Controlled invalid rows fail before use. No existing source row was rewritten. |
| E1 | P2 | Every candidate performed repeated conversion, schedule matching and link construction. Coverage checks repeatedly scanned 1,275 polygon vertices. | Bounded per-engine estimates, small pure-function caches, detached results, a civic grid and latitude bands. Price and geometry checks reran after profiling. See [measurements](PERFORMANCE_REPORT.md). |
| E2 | P2 | Exact distance ties inherited input order. There was no method to compare uncapped sets. | Add stable record and station tie-breaks and an offline comparison method. Preserve the public limit. The original best-before-truncation logic was correct. |
| D2 | P3 | The root README only named the project. Operational assumptions were scattered. | Installation, scope, limits, regression evidence and replay instructions now accompany the implementation. |

## Data integrity and outstanding exposure

- All 300 supplied export checks passed. The independent replay compared 10,585 legacy rows across 22 CSV and SQLite tables after typed conversion. The database integrity check returned OK with zero reported foreign-key violations. It has limited declared constraints. Application joins are checked separately. Legacy JSON master values and compared nested rates, restrictions and benefits agreed. Both point layers agreed with the corresponding CSV coordinates and attributes. All 1,170 location identifiers occurred in the 1,306 legacy guide cards. Presence does not validate card wording.
- The cleaned set has 1,170 locations, 920 meters, 250 facilities, 5,481 tariffs, 415 restrictions, 1,170 hours rows, 51 Stanley Park stations and 14 conditional offers. The 535 overnight rows and the 14 offers are already represented in the 549 free-table rows. The engine does not count the benefit subset twice.
- Of 5,481 tariff records, 300 blank amounts remain unknown, 5,472 lack a validity date, 1,742 are partially verified and 16 are conflicting. The underlying review register still contains 411 high-severity open items and eight guarded critical items. These are inherited issue rows, not newly verified incidents. The December snapshot cannot support an automatic final quote.
- 115 of 250 facility references lack an entrance note. Even a named entrance can have only a building pin. There are 71 repeated location coordinates beyond the first occurrence. Sixteen facility pairs share a normalized address or sit within 25 m, including three pairs with two manual-comparison listings. They include separate floors at The Post. The audit kept them distinct pending operator evidence. See `possible_duplicates.csv`.
- Rebuilding the area union and its degree buffer reproduced the shipped coverage exterior. There is no source City feature bundle or original OSM PBF for exact graph and canvas regeneration. Eight no-turn-on-red rules need signal state. The app can assume it waits for the permitted phase. Multi-way, conditional, grade-separated, barrier, seasonal access and emergency changes remain incomplete.

## Engineering scorecard

Each dimension uses five ordered criteria in the last column. Each earns **20** for a demonstrated control, **10** for partial evidence and **0** for a missing or failed control. The vectors give each mark in order. These are review scores for this application and test scope. A zero for absent evidence withholds credit. It does not measure an observed error rate. Independent real-world accuracy for pin positions, physical access, operator charges, lawful routes and availability is **unverified**. There is no overall average that can override a release blocker.

| Dimension | Before /100 | After /100 | Evidence in scoring order | Before → after |
| --- | ---: | ---: | --- | --- |
| Geographic accuracy | 50 | 80 | coordinate order, regional sub-centimetre arithmetic, reproducible boundaries, polyline WGS84 agreement, independent survey | 20/0/20/10/0 → 20/20/20/20/0 |
| Pin placement | 50 | 70 | canvas inverse, drag check, duplicate civic handling, pending-response isolation, surveyed doors | 20/20/0/10/0 → 20/20/10/20/0 |
| Road matching | 40 | 70 | exhaustive score agreement, distance guard, street consistency, explicit gaps, verified level and access | 20/10/10/0/0 → 20/20/10/20/0 |
| Routing correctness | 60 | 80 | independent shortest paths, all encoded turns, partial arcs, radius and reconstruction, independent network | 20/0/20/20/0 → 20/20/20/20/0 |
| Price accuracy | 40 | 70 | minute meter math, ceilings, conflicting products, dates and gates, current operator confirmation | 20/0/10/10/0 → 20/20/20/10/0 |
| Data integrity | 60 | 70 | source reconciliation, startup checks, missing-value policy, physical duplicates, current field proof | 20/10/20/10/0 → 20/20/20/10/0 |
| Search recommendations | 60 | 70 | scoped independent rankings, global best, stable identity ties, full eligibility evidence, live truth | 20/20/10/10/0 → 20/20/20/10/0 |
| API reliability | 50 | 80 | ordinary contract, malformed requests, local burst completion, response isolation, production service testing | 20/10/0/20/0 → 20/20/20/20/0 |
| Code quality | 60 | 70 | module boundaries, data contracts, clear algorithm invariants, function size, annotation depth | 20/10/10/10/10 → 20/20/10/10/10 |
| Maintainability | 50 | 70 | offline setup, regression breadth, documented refresh, policy configuration, full asset replay | 20/10/10/10/0 → 20/20/20/10/0 |
| Performance | 60 | 80 | sub-100 ms one-client p95, 50-client p95 under 1.5 s, bounded process footprint in sample, single tree, sustained varied demand | 20/0/20/20/0 → 20/20/20/20/0 |
| Scalability | 20 | 60 | read-once inputs, bounded active handlers, 500 error-free requests, multi-core capacity, endurance | 20/0/0/0/0 → 20/20/20/0/0 |
| Automated testing | 40 | 90 | original suite, independent geometry, price oracle, real-browser coverage, core line target | 20/0/0/0/20 → 20/20/20/10/20 |
| Documentation | 40 | 90 | root start, endpoint contract, assumptions, measured evidence, rebuild provenance | 0/20/10/0/10 → 20/20/20/20/10 |
| Production readiness | 20 | 40 | local acceptance, transparent limits, access and pricing sign-off, operational controls, monitored pilot | 10/10/0/0/0 → 20/20/0/0/0 |

The latency cutoffs are audit yardsticks for comparison, not contractual service levels. For the next step, **MVP ready**, restrict the initial inventory to verified access points and reproducible operator terms, handle stale records and ambiguous permissions explicitly, and pass the release checks in [the roadmap](PRODUCTION_ROADMAP.md). The app remains a functional prototype until those conditions hold.
