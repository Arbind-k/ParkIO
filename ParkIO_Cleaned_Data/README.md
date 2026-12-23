# ParkIO | Vancouver parking data

**Independent audit · 21 December 2026 · CAD · America/Vancouver · WGS 84**

Use this snapshot for analysis, dashboards and supervised cost comparisons. No record supports an unattended final quote, permission to park or live vacancy. Exact signs, the payment number, vehicle eligibility, temporary bans, event rules, taxes and exit conditions still need confirmation.

## Start here

1. Open `01_Cleaned_Data/parking_locations.csv`. Its 1,170 identifiers cover 920 meter records and 250 facility references. A location ID can represent a whole system, a particular listing or a meter serving several spaces.
2. Join `parking_rates.csv`, `parking_restrictions.csv` and `parking_hours.csv` to the master on `location_id`. Summarize each child separately first. A direct join of two many-row tables multiplies records. Keep the most restrictive use policy from the location and product.
3. For an ordinary car estimate, filter the location and hourly tariff to `use_policy = meter_estimate`. This yields 535 source-screened references, 511 distinct points and 431 City codes. This cutoff is conservative. It uses the source shortlist for a reproducible low-risk comparison group. The other 295 ordinary search records require another sign or location check. The remaining 90 meter records stay outside ordinary search.
4. Use the guide in `06_Documentation/data_dictionary.csv` and the join list in `table_relationships.csv`. Start operational review with the critical and high rows in `05_Manual_Review/manual_review_required.csv`. Look up evidence with `source_id` or `evidence_source_id` in `parking_sources.csv`.
5. Use `parking_verifications.csv` to see the date, scope, evidence points and caps for each location. A verified City record may still carry an absolute restriction. Apply eligibility before price.

## Contents

| Directory | Contents |
|---|---|
| 01_Cleaned_Data | Analysis tables, mappings, filters and authority references |
| 02_Audit_Reports | Inventory of all 32 files, issues, scorecard, profiles, missingness, before and after, and URL register |
| 03_Change_Logs | Every original CSV record, value changes and duplicate candidates |
| 04_Validation | Source comparisons, independent tests, public evidence, fee scenarios and final validation |
| 05_Manual_Review | Open and high-risk exceptions, partial evidence, disputed claims, invalid original fields and leads |
| 06_Documentation | Field definitions, SQLite structures, original-to-output column map, relationships, validation script and licence |
| 07_Historical_Data | Prior change statements, unaltered guide card and coverage snapshots, superseded offer, Board comparisons and future schedule |

The 22 direct CSV counterparts preserve 10,585 original rows. Their 250,430 source cells can be reconstructed with the mappings and change log. Seven substantive field changes represent one revised Fairmont package across four CSVs. The hotel now includes one vehicle for qualifying BC, Alberta or Washington residents with proof. Booking and stay deadlines are both April 29, 2027. Terms appear in the hotel’s [published offer](https://www.fairmont.com/en/hotels/vancouver/fairmont-hotel-vancouver/offers/pacific-northwest-alberta-residents.html). Another 17,144 edits standardize money and Boolean formatting. Added columns and derived tables are outside the cell edit count. The raw HTML snapshot keeps the original wording. Use the cleaned rate table for analysis.

## How to interpret the data

- The master is the starting point. Facilities and meters repeat some master attributes for convenience. Operator summaries cover facilities, while the operator dimension also includes the City. The master, facility subset and meter subset must never be summed together.
- `parking_price_caps`, `parking_discounts`, `caps_and_discounts` and `weekly_and_multiday` are tariff subsets. `free_parking` has 535 conditional off-hours references and 14 customer or loyalty offers. `conditional_offers` contains those same 14. All 549 entries require conditions. No unrestricted free option is certified.
- `meter_price_changes` compares two bands on the same day. It is not price history. `parking_price_history` contains the Board's published 2026 comparison values and 2027 amounts only. The broader market lacks a repeated time series. No historical prices were inferred.
- A blank is unknown, unavailable or inapplicable. Consult the field-specific denominators in the missing-values report. Five event prices require a quote and 295 off-hours review rows omit the fee by design. A zero is an explicit charge or benefit. Unknown availability remains unknown everywhere.
- `conditions_only` permits explanation of a benefit after eligibility checks. `manual_comparison` is descriptive. `check_meter` needs additional review. `restricted_or_special` requires the applicable product or access class. `hold` and `exclude_general` must be withheld from ordinary car comparisons. These columns are indicators. CSV files do not enforce downstream behaviour.
- `hours_basis = fee_period` identifies paid hours only. The 88 simple facility schedules include 17 with unspecified days. Another 120 schedule notes need interpretation and 42 are absent. An interval that ends earlier than it starts crosses midnight. TV Towers' source cutoff 24:00 becomes 00:00 the next day. An explicit 24/7 schedule is marked all_day. Equal tariff clocks require review. A blank limit is not evidence of unlimited parking. The raw meter label and unit_limit_status distinguish these cases.
- `location_zones` separates slash-delimited codes by operator. It does not establish which app accepts which code. The same number can cover distinct vehicle classes. `licence_links` holds possible matches only. `municipal_lot_links` maps 28 groups to 31 references. No link establishes title, public access or an independent capacity.
- `research_leads` remains excluded. One subscription lead at i143 was absent from the guide but present in the CSV and JSON. The guide snapshot contains 1,306 cards, including 40 unmatched licences and 45 displayed leads. `coverage_snapshot` stores input claims. Use the validation files for new conclusions.
- The points are block markers, property references or operator pins. Distances use NAD83 / UTM zone 10N. The 2002 shoreline test is a coarse screen. Exact bays, entrances and current water edges were not surveyed.

## Import and reproduce

Import as UTF-8 comma-separated text with a header. Read text first and cast only named columns using the dictionary. Preserve zeroes in IDs, codes and lot numbers. Dates follow YYYY-MM-DD. Local times use HH:MM. Money uses decimal CAD. Empty strings represent blank fields. The historic snapshots contain JSON in quoted text. Wide geometry cells can exceed spreadsheet limits. Use area_vertices in those tools.

- PostgreSQL or PostGIS users can stage text with COPY CSV HEADER, cast blanks with NULLIF, then enforce key constraints using the relationship file. Load WKT with ST_GeomFromText(wkt,4326). The Main Street supplement is a MultiPoint.
- SQLite users can import the header-bearing tables in CSV mode, then create unique indexes on the dictionary keys. Enable foreign-key checks on each connection after creating constraints.
- Power BI users should select Transform Data, disable automatic type inference for identifiers, and set one-to-many relationships from dimensions. Use separate measures for count distinct, charge and capacity.
- Python users can use pandas.read_csv(path, dtype=str, keep_default_na=False). R users can use read.csv(path, colClasses="character", na.strings=character(), check.names=FALSE).
- From the extracted directory run `python3 06_Documentation/validate.py /path/to/ParkIO-main.zip`. Omitting the last argument checks the exports and original row digests without opening the input. The script writes CSV results to standard output. Redirect outside this directory. It uses the Python standard library. It does not reconnect to sources or repeat the research.

Original archive SHA-256 is `949cf27962d92f147303672c12332ef9e37cb2c76999a698623ccfe22f15a037`. The historical original_zip_sha256 in coverage metadata belongs to an earlier package. Source rows include the header as line 1. All source records were single-line. Audit references use input numbering. The generated content keys are deterministic for unchanged rows. Preserve the crosswalk and persistent parent IDs when a source record changes.

## Evidence, scoring and updates

The audit distinguishes a verified published amount or term, partial support, conflicting claims, unverified evidence and inaccessible tariff content. Outdated text is archived with a corrected issue. A dollar-value token alone does not establish what it buys. HTTP success does not establish that a client-rendered page supplied a tariff. The register separates direct retrieval from web document review. A source may have a failed direct request and a successful independent web read. The two supplementary references outside the 391 URL strings are the City shoreline and licence mirror. Map links were parsed locally.

The weighted score is an evidence and structure index. Each category averages its component fractions without weighting by group size. Apply the stated category weights to unrounded means. score_components.csv records every numerator, denominator and weight. Unknown truth is not classified as an error. The factual component measures substantiation. Overall real-world accuracy cannot be inferred from this sample. Validity measures specified syntax and range tests only. The source schema has seven table-level primary keys among the 22 primary tables. Every counterpart now has a tested key. CSV itself cannot enforce that key.

The separate per-table structural score awards 40 points for required-cell completeness, 30 for valid cell formats, 15 for freedom from exact duplicated rows and 15 for a declared and checked primary key. Reuse the original field set when comparing. Optional fields and derived columns are excluded from the completeness denominator. The raw blank count includes both applicable and optional blanks. Restriction days requiring a sign check count as unresolved even with text present.

For each location add 20 points for an agency or operator source, 15 for a meter match or freshly confirmed price or offer, 20 for a positive charge and complete basic time fields, 15 for a reconciled master record, 10 for a checked coordinate or nearby property point without spatial flags and 20 for no flagged contradiction. The contradiction test includes source price conflicts and review text mentioning conflicts, differing terms, extended hours or missing limits. A conflict caps the score at 49. Missing positive prices and unsupported listings cap at 59. Facilities without a confirmed positive price among listed prices cap at 74. Other facilities and meters requiring checks cap at 79. Screened meters cap at 95. These are conservative judgement rules. The bands are very low below 50, low at 50–64, moderate at 65–79, high at 80–94 and very high at 95–100. No score is a probability.

Retain every original release. Refresh municipal data and source URLs, preserve dated offers, compare changes to stable keys, recheck event overrides and exceptional terms, then rebuild and rerun validation. Recheck any sign or gate uncertainty before a consumer recommendation. The source collection shows no Indigo tariff text on its client-rendered pages. There is no separately identified WestPark listing. Coverage outside the four named areas, private inventory completeness and on-site accuracy remain unknown.

## Attribution

Contains information licensed under the Open Government Licence – Vancouver. Review the [City licence](https://opendata.vancouver.ca/pages/licence/) and [licence text](https://vancouver.opendatasoft.com/pages/licence/). The original MIT notice is preserved in 06_Documentation. Review third-party terms, reproduction rights, privacy and commercial reuse separately before redistribution. No site inspections, live occupancy checks or legal clearance were performed.

