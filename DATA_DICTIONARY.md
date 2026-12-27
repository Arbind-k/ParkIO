# Data and provenance

The supplied records remain unchanged. Read [the export guide](ParkIO_Cleaned_Data/README.md), [column definitions](ParkIO_Cleaned_Data/06_Documentation/data_dictionary.csv), [relationships](ParkIO_Cleaned_Data/06_Documentation/table_relationships.csv) and [reconciliation output](verification/after/reconcile.json) alongside this runtime guide.

| Source | Role and keys |
| --- | --- |
| `ParkIO_Cleaned_Data/01_Cleaned_Data/parking_locations.csv` | 1,170 unique location_id values. WGS84 pin, kind, operator_id, source_id, access, vehicle, use_policy, verification_status and source dates. A reference can cover multiple spaces. |
| `parking_meters.csv` and `parking_facilities.csv` | 920 meters and 250 facilities. Join by location_id. Payment zones and addresses are not unique keys. |
| `parking_rates.csv` | 5,481 rate rows. Rate ID and location_id identify product, amount, unit, applicability, date range, tax and source. No price can imply a vacancy. |
| `parking_hours.csv` and `parking_restrictions.csv` | Hours evidence and 415 restriction entries. Join on location_id. Operator notes sometimes require a manual schedule in clock.py. |
| `free_parking.csv` and `conditional_offers.csv` | 535 meter references and 14 conditional offers. The 549-row combined export already includes those offers. No blanket free parking entitlement. |
| `stanley_park_stations.csv` and `07_Historical_Data/park_board_2027.csv` | Station-specific rules under a parent lot, plus dated approved rate exceptions. |
| `05_Manual_Review/research_leads.csv` | Sourced leads and community context. Distinct from a matched operator price. |
| `backend/assets/city.json.gz` and `roads.json.gz` | Local canvas, address/venue index, geometry, directional edges and junction restrictions. The road extract is dated December 19, 2026. |
| `data/` | Preserved legacy CSV, JSON, SQLite, GeoJSON and guide. Used for independent reconciliation. The application reads the cleaned export. |
| `verification/` and `audit/` | Current before/after evidence and the original historical audit respectively. Neither is an occupancy feed. |

## What the records support

- The most recent source check is December 21, 2026. Verification labels comprise 920 verified, 192 partially verified, 47 inaccessible, nine conflicting and two unverified. There are 250 missing individual verification dates. All 1,170 public_quote_allowed values are FALSE. Use only for supervised planning and comparison pending permission and rate review.
- Ordinary source policy includes 535 meter estimates and 128 manual facility comparisons. Six meter street mismatches are withheld. One facility lacks a usable mapped approach. Multiple station points can represent a single location ID. The count of search results also depends on time, radius, eligibility and address grouping.
- Among unique road-matched, ordinary candidate IDs after wrong-street exclusion, 427 have documented credit-card meter support, 38 have one usable clearance, 35 have explicit public all-day access and ten have evidence of a private site with public access. These counts precede trip filtering.
- Two EV and 33 accessibility-specific rows exist in the full inventory. Neither eligibility, connectivity nor compatible general inventory can be established for those special stalls. Surface, underground, universally covered, oversize and connector filters need a reliable classification and eligibility record. The underground text for i1790 is tied to guest or monthly access.
- All IDs and coordinates reconcile across the checked representations. The 71 pairs sharing exact coordinates are retained. Repeated coordinates can describe different meter sides, products or zones. No input point fell outside the tested coverage boundary. Two existing approach adjustments leave the source coordinates intact. The [original access report](audit/PRICING_AND_ROUTES.md) explains the supporting evidence.
- Capacity is populated for 205 locations. All 1,170 availability fields are unknown. There is no verified timestamped vacancy history, turnover ledger, trustworthy meter payment series or arrivals/departures feed. See [the observation schema](MACHINE_LEARNING.md).

A new snapshot needs new key, policy, date, source, mapping, billing and route checks. Explicitly reconcile every changed representation. Keep historical inputs read-only and preserve City, OpenStreetMap and operator attribution.
