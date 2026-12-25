# Test results and replication

> **December 22 archive.** For the December 23 build, see [pricing, route results and changes](PRICING_AND_ROUTES.md). New measurements are in `evidence/current`. The following report describes the earlier build.

**56 of 56 tests passed on the revised tree.** The original 20 tests were preserved byte for byte. A direct run took 3.919 seconds, the measured coverage run 9.236 seconds. The initial baseline passed 20 of 20 in 5.055 seconds. The same data and graph were used throughout.

## Evidence ledger

| Exercise | Original | Revised | Evidence |
| --- | --- | --- | --- |
| Original suite | 20 pass | 20 pass | `before/original.log`, `after/tests.log` |
| Added tests | 36 exercised, 23 methods with one or more negative outcomes | 36 pass | `before/regressions.log`, `after/tests.log` |
| Source export assertions | 300 pass | 300 pass | `source_validation.csv`, `data.json` |
| Local Chromium | 15 of 17 | 17 of 17 | `browser.json` |
| Independent meter and hand calculations | 11,278 of 11,282 | 11,282 of 11,282 | [Price cases](PRICING_VALIDATION.csv) |
| Independent eligible rankings | 108 of 108 | 108 of 108 | `ranking.csv` |
| Returned shortest routes | 3,630 of 3,630 | 3,384 of 3,384 | [Distance cases](DISTANCE_VALIDATION.csv) |
| Forced turn challenges | 0 of 18 | 18 of 18 | `turn_routes.csv` |
| Exhaustive snap comparisons | 802 of 802 | 797 of 797 | `snaps.csv` |
| Local HTTP benchmark | 489 of 500 | 500 of 500 | `performance.json`, `http_*.json` |

Relative evidence names in the table refer to `audit/evidence/before` and `audit/evidence/after`. Baseline versions of both primary validation CSVs are in the before folder. The 36 new methods produced 21 assertion failures and 10 errors, including subtests, on the old code. These counts overlap within methods. Errors include missing new contracts, missing validation helpers and an HTML method error where JSON was expected. They are not 31 distinct original defects. The replay ran in a disposable copy and retained the new tests separately.

## Coverage

Coverage.py 7.18.0 with branch measurement, standard unittest discovery. Counts use executed statements and taken branch destinations. The like-for-like calculation core is clock, geo, pricing and search. It excludes tests, the server, CLI, data validation code and offline builders.

| Module | Original lines | Revised lines | Original branches | Revised branches |
| --- | ---: | ---: | ---: | ---: |
| clock | 105/109 (96.33%) | 107/110 (97.27%) | 34/38 (89.47%) | 35/38 (92.11%) |
| geo | 289/300 (96.33%) | 342/357 (95.80%) | 155/174 (89.08%) | 171/192 (89.06%) |
| pricing | 273/304 (89.80%) | 349/369 (94.58%) | 156/182 (85.71%) | 200/220 (90.91%) |
| search | 299/320 (93.44%) | 363/374 (97.06%) | 141/160 (88.12%) | 169/178 (94.94%) |
| Calculation core | 966/1033 (93.51%) | 1161/1210 (95.95%) | 486/554 (87.73%) | 575/628 (91.56%) |
| integrity | New | 67/69 (97.10%) | New | 60/62 (96.77%) |
| server | 72/86 (83.72%) | 115/132 (87.12%) | 17/22 (77.27%) | 36/42 (85.71%) |

The core exceeds the 90% line goal. Branch coverage is lower for uncommon place fallbacks, damaged graph rows, disputed station products, tariff guards and empty paths. `coverage.json` lists individual missing lines and branches. The CLI ran in separate processes, outside the coverage harness. Offline generators require unavailable external source bundles. Coverage does not prove that every ticket or curb interpretation is correct.

## What was actually checked

**Billing.** The unchanged suite reruns 10,700 guide calculations for screened meters without stay limits for that isolated arithmetic check, plus 16 archived scenarios. Independent `prices.py` reads the wide meter fields instead of using production rate windows to derive expected values. It checks 535 screened records × 21 start and duration combinations, with stay limits enforced. It prorates in Decimal and rounds once after accumulation. Forty-seven separately worked examples cover day and evening caps, ceilings at 09:00, partial blocks, first-hour minimums, 18:00 changes, overnight time, weekends, Christmas, gate closures, early birds, uncertain event prices, 2027 fees, conditional eligibility, expiry and explicit holds. The combined outputs contain 8,447 modeled estimates, 2,833 expected withholdings and two conditional benefits. Empty expected amounts require withholding. Zero denotes an explicit waiver or qualifying benefit. The 24-hour input limit is enforced. Multi-day passes, hotel qualification, minimum app fees and unsupported tier combinations remain outside ordinary quotes.

**Ranking.** The reference enumerates every candidate from the cleaned snapshot for eight origins and nine origin/radius combinations. It shares matched endpoints, then uses the independent directed-state solver with no search-radius pruning. The reference reconstructs eligibility, monetary totals, deduplication, ordering, counts and first choices for paid and waived meters. Nearby in-scope garage tariffs are separately transcribed. An unexpected in-range garage raises an error instead of silently skipping it. Six scenarios include weekend changeover, Christmas, an event, an evening waiver, a longer stay and a standard daytime search. Two sorts and limits produce 108 checks. The test includes a 10 m empty area and a 1.2 km park search. This is exhaustive **per tested query**, not a validation of every garage or all possible dates. Conditional offers, tips and event groups have separate tests and do not enter the ordinary cost ranking. The uncapped regression checks radius monotonicity across all five groups, with fixed time and identity keys.

**Location and path.** Seeds 164 and 20261222 fix probe and grid samples. The unit suite also uses seeds 49 and 1234 for metric invariants and coverage membership. Road-coordinate and route-length references are independent of ParkIO calculations. See [the geospatial report](GEOSPATIAL_VALIDATION_REPORT.md) for applicability, graph assumptions, offsets and tolerances. The route sample is larger than the distinct-pair count due to repeated labels, station identity and offer rows.

**API and browser.** Tests exercise all exposed endpoints on 127.0.0.1. They cover numeric bounds, date errors, unknown inputs, duplicate keys, non-finite values, malformed UTF-8, ambiguous and absent locations, unsupported methods, overlong requests, error fields, separate concurrent arrivals, response mutation, startup and shutdown. The browser harness used Playwright with Chromium 158.0.8127.0. The system browser launcher was incomplete and the default browser download failed. An alternate installed Chromium binary was passed via `CHROMIUM`. No server policy was disabled. Instrumentation captures the actual request and recorded blue canvas line. It checks markers, labels, selection, point inversion, map clicks, pin drags, filters, suggestion choices, ambiguity, narrow layout and delayed replies. A held real response released after a new edit reproduced stale results on the original build. Consecutive committed pin changes were already ordered correctly. No tested script errors occurred. Safari, Firefox, mobile touch hardware, a production proxy and accessibility tooling were not exercised.

**Clock.** All 22 configured holiday dates for 2026 and 2027, historical folds, leap-day arithmetic, invalid dates, month/year rollover and UTC offsets were checked. The system zoneinfo database was 2026c. Thirty-six monthly comparisons covering 2025–27 agreed with the application. The explicit post-March offset provides compatibility on older hosts. The time policy was checked against the [BC government announcement](https://news.gov.bc.ca/releases/2026AG0013-000209) and [provincial time update](https://engage.gov.bc.ca/govtogetherbc/engagement/daylight-saving-time/). The [provincial holiday list](https://www2.gov.bc.ca/assets/gov/employment-business-and-economic-development/employment-standards-workplace-safety/employment-standards/factsheets-pdfs/working_in_bc_poster.pdf) informs the default calendar. Operator observance can differ. These public references supply calendar context only. All route, API and price testing used local inputs.

## Reproduction

From the root with the optional virtual environment activated, use fresh output paths.

```sh
python3 -m unittest discover -s backend/tests -v
PARKIO_TEST_PORT=0 python3 audit/scripts/run.py ../validation-new --browser --benchmark
PARKIO_TEST_PORT=0 python3 audit/scripts/run.py ../validation-old --before --browser --benchmark
```

The baseline is reconstructed from the before inventory and eight original files saved with an extra `.orig` extension. Finder metadata is excluded. The script verifies every restored input hash. It does not write into the application. The reconstructed tree has 126 original files after that exclusion. The report's original count includes the Finder file. A replay of both versions produced identical corresponding numerical CSVs within each version. Durations, current timestamps, installed browser version and memory measurements will vary. The runner fails on unexpected corrected exceptions. HTTP load errors are reported separately.

Raw measurements are synchronous observations using the supplied code. They provide no external operator confirmation, independent street survey, legal opinion, commercial licence clearance, security certification or production service guarantee.
