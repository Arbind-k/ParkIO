# Release roadmap

> **December 22 archive.** For the December 23 build, see [pricing, route results and changes](PRICING_AND_ROUTES.md). New measurements are in `evidence/current`. The following report describes the earlier build.

**Current classification · Functional prototype.** Use the existing planner for supervised local comparisons. The next milestone is an MVP with a small, verified service area. The checkpoints below are proposed engineering gates. They are not external standards.

## P0 · Establish a trustworthy pilot inventory

| Action | Evidence required to advance |
| --- | --- |
| Resolve the six quarantined meter streets, easy-54 and the Aquarium PP16 loop first. Review all flagged approaches and any missing entrances in the proposed pilot. | Record the exact inbound road, travel direction, entrances by level, exits, gate times, payment number and dated field evidence. Keep any unresolved option outside an actionable recommendation. |
| Verify actual checkout amounts for pilot products. Start with EasyPark 90, Impark 1646, day resets, event venues, taxes, minimums and allowed vehicle classes. | Retain redacted operator terms, dated test receipts or machine observations. Replay each boundary case against those observations. Withhold a quote without complete terms. |
| Make price confidence and expiry enforceable. Handle temporary prohibitions and conflicting restrictions. | Every actionable record has an owner, applicability period, review date and fallback to unknown when stale. Reconcile the inherited high-severity open issues relevant to the pilot. |
| Audit the geometry sources and legality of the route, including the 18 fixed turn cases. | Obtain a dated independent network or permitted field traces. Match the route objective and endpoints. No unresolved prohibited traversal, missing gate or unsupported entrance in the pilot. |

**MVP decision.** Advance only for the inventory that passes these checks. Preserve the comparison-only mode for unverified records. A vacancy claim requires separate live evidence.

## P1 · Prepare a private beta

1. Ask whether the pin is a destination or a starting location. Support a separate vehicle origin only with consent. Keep the current road-only API version stable. Add a pedestrian mode only with validated exits, sidewalks, crossings, paths, stairs and accessibility constraints. Never multiply a drive by a walking factor.
2. Pin original City and OSM source files with checksums, record ingestion dates and build dependencies, preserve unsupported way and restriction counts and compare graph and map diffs before activation. Add turn-history support for via-way and conditional restrictions. Separate bridge and tunnel levels, curb side and rail or water barriers.
3. Move gate overrides and entrance hints into reviewed, versioned records with provenance. Confirm weekday, holiday and operator-specific exceptions. Refresh the 2027 snapshot before its validity horizon. Require an explicit policy for bookings longer than 24 hours.
4. Build a versioned release process with staged imports, automatic integrity and route checks, rollback to a verified snapshot, and reproducible test fixtures. Confirm source rights and attribution for the proposed distribution.
5. Replace the local development server for any externally reachable service. Define transport, access, resource limits, redacted telemetry, readiness checks, isolation, backups and an incident response owner. Test browser accessibility, mobile touch and real-device accuracy.

**Private beta decision.** Pilot on an isolated, monitored service with a tested rollback, controlled participants and no unresolved high-impact pilot discrepancies.

## P2 · Qualify a public beta

- Exercise cold searches, high-cardinality times, realistic arrival bursts, repeated pan/drag flows, slow clients and extended workloads. Measure p50, p95, error rate, queueing, CPU and memory across repeated runs. Define measurable service targets against the actual user workload.
- Investigate path-tree cost before adding a database or distributed cache. If capacity requires workers, size memory per worker and test synchronized data refresh. Keep any cache scoped to the source version.
- Introduce a reviewed event calendar and curb update process. If occupancy feeds exist, display source, observation age, coverage and expiry. Revert immediately to unknown if freshness or coverage fails.
- Track user reports of wrong prices or inaccessible entrances. Reproduce and quarantine affected records, log decisions and rerun the field checks before reinstatement.

## P3 · Production operations

Require sustained monitored pilot results, accessibility and privacy review, commercial source permissions, tested recovery and a maintenance calendar. Review the scorecard against field data. Arithmetic agreement on a shared graph alone cannot satisfy a production gate.
