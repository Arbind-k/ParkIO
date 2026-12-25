# Reproduce and review the ParkIO audit

Start with the [December 23 pricing and route review](PRICING_AND_ROUTES.md). The [December 22 engineering audit](BACKEND_AUDIT_REPORT.md) remains available for comparison. The [project README](../README.md) includes macOS and VS Code setup. Run the commands below from the directory containing `backend`, `audit` and both source folders.

## Run the app

```sh
python3 -m backend
```

Open [ParkIO on this computer](http://127.0.0.1:8000/). Press Control+C to stop. For a quick check run `python3 -m unittest discover -s backend/tests -v`.

## Reproduce the evidence

The audit uses CPython 3.12 and the optional packages in this directory. Install dependencies in a virtual environment, then run the original and revised validations into separate new directories.

```sh
python3 -m venv .venv
source .venv/bin/activate
python3 -m pip install -r audit/requirements.txt
python3 -m playwright install chromium
PARKIO_TEST_PORT=0 python3 audit/scripts/run.py ../original-run --before --browser --benchmark
PARKIO_TEST_PORT=0 python3 audit/scripts/run.py ../revised-run --browser --benchmark
python3 audit/scripts/short_stays.py ../revised-run
python3 audit/scripts/approaches.py ../revised-run
python3 audit/scripts/arrival_examples.py ../revised-run
python3 audit/scripts/meter_browser.py ../revised-run
python3 audit/scripts/all_routes.py ../revised-run/network
```

The original run deliberately records the old pricing, browser and turn failures. Each run generates fresh results alongside the project. It never replaces the included measurements. To confirm the extracted files on macOS, run `shasum -a 256 -c audit/MANIFEST.sha256` before editing.

| Question | Evidence |
| --- | --- |
| What changed on December 23? | [Pricing and routes](PRICING_AND_ROUTES.md) · [Results](evidence/current/) |
| What was corrected and why? | [Decision and defects](BACKEND_AUDIT_REPORT.md) · [Changes](CHANGELOG.md) |
| How does the code work? | [Architecture](ARCHITECTURE.md) · [HTTP API](../backend/README.md) |
| How accurate are the road distances? | [Method](GEOSPATIAL_VALIDATION_REPORT.md) · [Per-route checks](evidence/current/DISTANCE_VALIDATION.csv) · [Pin decisions](evidence/current/pins.csv) |
| Which costs and rankings were checked? | [Per-stay checks](PRICING_VALIDATION.csv) · [Rank comparisons](evidence/after/ranking.csv) |
| Are the data and tests complete? | [Validation and coverage](TEST_RESULTS.md) · [Source inventory](evidence/before/inventory.csv) |
| What blocked a release? | [Performance](PERFORMANCE_REPORT.md) · [Release plan](PRODUCTION_ROADMAP.md) |

These records concern the supplied snapshot only. Preserve string identifiers when importing CSVs. Treat blank numeric cells as unknown or inapplicable. The 0.00 cases have explicit waiver or benefit rules.
