# Engineering changes

> **December 22 archive.** For the December 23 build, see [pricing, route results and changes](PRICING_AND_ROUTES.md). New measurements are in `evidence/current`. The following report describes the earlier build.

The two file catalogues record the exact hashes before and after this audit. All source directories retain their original relative layout. The following is the complete list of application changes.

| Path | Reason and effect |
| --- | --- |
| `README.md` | Replaced the single title with local setup, working example, semantics, tests, troubleshooting and reproduction. |
| `backend/README.md` | Updated API contract, distances, exclusions, local service guidance, setup and evidence link. |
| `backend/clock.py` | Bounded memoization of day matching by the immutable visit and day offset. The supported time zone rule was retained. |
| `backend/geo.py` | Replaced spherical road lengths with local ellipsoidal scales. Preserved map coordinates, standardized polygon boundaries, indexed address and polygon lookups, disclosed civic ambiguity, retained snap precision and fixed distinct-way U-turn rules and mandatory reversals. |
| `backend/integrity.py` · new | Consolidated validation, reference checks, bounded numeric fields and joining logic. Reject incoherent exports early. |
| `backend/pricing.py` | Guarded ambiguous tariff combinations and expiring passes, applied supported daily ceilings, merged redundant cap transitions and cached price conversion. |
| `backend/search.py` | Reconciled records on load, limited implausible matches, separated road and straight-line distances, added warnings, deterministic secondary keys, uncapped offline comparison, bounded estimates and detached results. Added precise arrival checks. |
| `backend/server.py` | Bounded request workers, increased the backlog and standardized handling of invalid JSON, incomplete bodies and method errors. |
| `backend/static/app.js` | Invalidated stale responses and marker targets, guarded suggestions, corrected station comparisons and displayed two excluded gaps and the direct distance without replacing the original design. |
| `backend/tests/test_audit.py` · new | Added 36 tests for real defects, controlled mutations, geometry, time, cache isolation, concurrency and contract behavior. |
| Root Finder metadata · removed | Removed the original .DS_Store from delivery. No program reads it. The original inventory records its hash. |

## Added audit material

| Paths under audit | Purpose |
| --- | --- |
| `README.md`, `BACKEND_AUDIT_REPORT.md`, `ARCHITECTURE.md`, `GEOSPATIAL_VALIDATION_REPORT.md`, `PERFORMANCE_REPORT.md`, `TEST_RESULTS.md`, `PRODUCTION_ROADMAP.md`, `CHANGELOG.md` | Decision, technical evidence, reproducibility, release plan and this change list. |
| `DISTANCE_VALIDATION.csv`, `PRICING_VALIDATION.csv` | Final per-result measurements and independent expected prices or withholding decisions. |
| `requirements.txt`, `scripts/run.py`, `scripts/smoke.py` | Optional dependencies, original-source reconstruction, CLI and real HTTP checks. |
| `scripts/inventory.py` | Inventory and hash inputs, rerun the existing export validator, compare local representations, rebuild the coverage polygon and profile source risk. |
| `scripts/reference.py`, `scripts/spatial.py`, `scripts/target_turns.py` | Independent SciPy turn-state graph, exhaustive segment and WGS84 checks, route witness checks and all 18 distinct-way challenges. |
| `scripts/prices.py`, `scripts/rank.py` | Reconstruct prices from wide meter records and hand-calculated cases, then independently exhaust eligible results for the specified query set. |
| `scripts/browser.py`, `scripts/benchmark.py` | Chromium contract, marker, drag and race checks, plus bounded loopback benchmark and profiling. |
| `baseline/` | Eight original versions of changed files with a .orig extension. Used only by the baseline replay. |
| `evidence/before/`, `evidence/after/` | Logs, full API examples, coverage, profiles, raw latency triples, file catalogues, validation rows, graph and data summaries, mismatches, browser observations and ranking comparisons. |
| `MANIFEST.sha256` | File integrity list for the packaged project, excluding the manifest itself. |

The backend entry point, original regression suite, two asset builders, compressed assets, HTML, CSS, licences, raw guide exports and the 74 cleaned-data files remain byte-identical. There was no deployment, push or update to an external service.
