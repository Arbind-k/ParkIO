# Availability research and release requirements

**Current status — unavailable.** The [inventory audit](DATA_DICTIONARY.md) found zero confirmed occupancy observations. Rates, capacity, licence records, mapped meters, anecdotal reports and historical changes lack a verified label for a specific arrival. No model was fitted. No accuracy, live percentage, confidence badge or availability award is justified. Planning works with `probability: null`.

## Authorized intake

Store one UTF-8 JSON object per line outside the project. Intake is offline and operator-controlled. A local report has no path into the verified outcomes table. No collection from external systems, devices or anonymous users runs automatically.

| Field | Meaning and validation |
| --- | --- |
| observation_id | Unique across the file. IDs and source identifiers allow 1–120 ASCII letters, digits and `_~.-`. |
| parking_location_id | Existing location_id from the cleaned export. Resolve any station-level ambiguity before importing. |
| observed_at, received_at | ISO instants with offset or Z. Observation precedes or equals receipt. Receipt cannot be in the future. |
| source_type, source_identifier | operator, sensor, field_audit or community, plus a non-personal identifier for the authorized data stream |
| available_spaces, total_capacity | Nullable integer counts. Available must be nonnegative, capacity positive and availability no greater than capacity. |
| availability_status | available, full, partial or unknown. Full is zero open spaces. Partial requires both counts, strictly between empty and capacity for available spaces. |
| observation_confidence | Nullable number from 0 to 1. Source quality metadata only. |
| verification_status | verified, unverified or rejected. Source authentication and review must precede a verified designation. |
| expires_at | Nullable offset timestamp after observation. Expiry limits current usefulness. A historical observation still describes its original time. |

Unknown keys, malformed lines, lines over 8,192 characters, contradictory counts, predicted source types, unknown location IDs and duplicate IDs fail ingestion. Record verification is an upstream responsibility. The parser cannot prove identity or permission.

## Run offline

Use a new output directory for every attempt. The guardrail works without scikit-learn. Install the optional environment before evaluating any dataset that could pass the guardrail.

```sh
python3 -m venv .venv
source .venv/bin/activate
python3 -m pip install -r backend/tools/requirements-training.txt
python3 -m backend.tools.availability "$HOME/parkio-private/observations.jsonl" "$HOME/parkio-private/run-001"
```

See [the empty input report](verification/after/empty-observations.json). A failed readiness check writes a reason, counts and `publish=false`. No candidate is generated. Keep the run directory private.

## Target and validation

- For each site and five-minute UTC bucket, use only verified operator, sensor and field audit outcomes. Available or partial gives 1, full gives 0. Drop unknowns, community entries and disagreeing buckets. Retain the latest receipt for that bucket. This estimates whether any open space was observed at that site near arrival. It cannot establish individual vehicle suitability.
- Split ordered unique times into 60% train, 20% validation and 20% test. Remove train and validation labels received at or beyond the next boundary. Require at least 100 examples and 20 of each outcome per partition and at least 28 days overall. These are minimum engineering checks, insufficient by themselves for release.
- Use cyclic Vancouver time-of-day, weekday and month, a weekend flag, holiday flag and training-site indicators. Do not include post-arrival data. Weather, event, price and recent occupancy inputs need historical as-of snapshots and documented latency before inclusion.
- Compare a training-only site mean with global fallback, logistic regression and a bounded random forest. Choose the learned candidate by validation Brier score. Compare once against the baseline on the reserved test period. The evaluator reports Brier, log loss, precision, recall, F1, ROC-AUC, average precision as the PR summary, binned calibration and expected calibration error. Decision metrics use 0.5. Single-class subsets have null ranking metrics. Report site, area, hour and known/new-site groups with at least 20 observations.
- `validation.json` records feature version, dataset SHA-256, counts, results and warnings. `candidate.json` stores coefficients or tree arrays. A portable evaluator checks agreement on seen sites and abstains on unseen sites. `shadow.jsonl` logs retrospective target, site, outcome and candidate probability. Aggregate test metrics also assess the underlying model on unseen sites. Review those separately from deployable coverage.

## Before any user-facing prediction

The offline evaluator always leaves publication disabled. Review source bias, missingness, seasonal coverage, event days, family of locations, uncertainty intervals and independent geographic and later time holdouts. Check both proper scoring rules against the historical baseline. Current review flags include site-mix total variation above 0.20, calibration error above 0.05, Brier deterioration above 0.03 and failure to improve both proper scores. These are diagnostics. They do not grant approval.

A future serving adapter must accept only a reviewed immutable version and supported locations, check feature and source freshness, record generation time, target arrival, model version and calibration evidence, and abstain when evidence expires. Run shadow comparisons before exposing an estimate. Monitor outcomes and subgroup performance, then retrain in a new directory under the same chronological rules. Revert to the previous validated artifact or disable serving and return null if coverage, calibration or drift deteriorates. There is currently no online inference service or scheduled retraining job.
