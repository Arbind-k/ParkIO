# ParkIO pricing and route review

**December 23, 2026 · Downtown Vancouver · CAD**

For a two-hour visit starting at 9:58 PM near Taylor Street, choose **Show $0 meters at 10:00 PM** to see options through midnight. If you park earlier, pay on arrival. Posted restrictions and event rules still apply. The app has no vacancy or checkout feed.

This build starts from the December 22 audited project, preserves the underlying parking export and street graph, and replaces the pricing, access matching and display code. Use the entire new folder. No previous patch is needed. [Run the map](../README.md) or [repeat the audit](README.md).

## Why the five-cent estimate disappeared

At zone 67231 the stored evening rate is $1.50 per hour. Two minutes cost five cents by arithmetic. The actual purchase depends on the machine or app. The [City parking guide](https://vancouver.ca/files/cov/parking-information-for-general-public.pdf) describes minute increments. The [City's explanation to Dunbar News](https://dunbarnews.ca/end-of-coin-meter-parking-riles-residents/) distinguishes one-minute app increments, newer machines offering steps as short as five minutes and older machines with a $1 minimum. The export cannot identify the exact payment channel or prove what it will sell in the last two minutes.

ParkIO uses **Check price** for any continuous meter payment under five minutes or under $1 before rounding. This conservative policy can hide a legitimate short app charge. It never turns a five-cent calculation into a guaranteed $1 price. The API returns null for the uncertain total and paid portions, preserves the route, and excludes the option from price rankings. A switch at 6 PM alone does not restart a payment. An overnight waiver separates evening and morning payments.

The timing suggestion runs from 9:30 PM through 9:59 PM. It moves the **arrival** and preserves the duration. It checks the route, drive limit, waiver, full time span and date rules again. The 30-minute cutoff is a product choice. The [Vancouver Parking Meter By-law](https://bylaws.vancouver.ca/2952c.pdf) sets out payment timing, exceptions and other restrictions. Arriving at 10 PM avoids the standard meter fee only where the full visit is allowed. No one should occupy a paid space while waiting for the fee to end.

[62 arrival checks](evidence/current/arrival_examples.json) cover every minute from 9:29 to 9:59 PM at each of two pins. At the Expo reference pin, 241 matching meter records within the 1.5 km drive limit qualified for the later two-hour search. The nearest examples included Abbott St, Pat Quinn Way and Expo Boulevard. The 500 block of Taylor St appeared first at the Taylor pin. Counts refer to deduplicated records, and a block can have multiple entries.

## What the lot will charge

| Regular visit | Planning estimate | Rule applied |
| --- | ---: | --- |
| 1221 Thurlow, 30 minutes | $3.00 | Full first hour |
| 1221 Thurlow, 61 minutes | $5.00 | First hour plus one additional 30-minute unit |
| 800 Burrard, 2:58–3:13 PM | $2.25 | One 15-minute purchase across a change in the maximum |
| 800 Burrard, 2:58–3:14 PM | $4.50 | Two started quarter-hours |
| Plaza of Nations entrance, 15 minutes at 10 AM | $0.70 | A listed 15-minute product |
| 605 Expo, 10:58–11 PM | $2.00 | A 120-minute unit under the regular tariff. Later exit fails the gate check |
| Stanley Park, 30 minutes in December 2026 | $4.25 | One winter hourly pass in the export |
| 774 Denman, 9:30–10 PM | $7.25 | One started hour |
| 774 Denman, 9:58–10:01 PM | $17.25 | An hour plus a separate $10 overnight flat under the split-window assumption |
| 510 Burrard | Check price | The operator page and the export disagree |

The examples use Tuesday, December 22, 2026. The estimate compares the visit with whole billing units, fixed-duration tickets, first-hour products, flat fees, day passes and applicable maximums. At Stanley Park the [City describes hourly and daily passes](https://vancouver.ca/parks-recreation-culture/stanley-park-parking.aspx). ParkIO models a started hour as a full pass. A larger purchased unit never extends gate hours. A facility may handle a partial final unit differently at checkout.

A maximum can change while the underlying product stays the same. ParkIO compares one uninterrupted ticket with independently priced segments when the same unit product covers the whole span. It keeps a cheaper applicable cap. A new base rate or flat fee still starts another band. Warnings describe these assumptions. Confirm taxes, app charges, event rules and how a specific lot handles a rate change.

Independent spot checks used [Precise ParkLink at Thurlow](https://www.vancouverparking.preciseparklink.com/1221-thurlow-street), [Burrard](https://www.vancouverparking.preciseparklink.com/800-burrard-street), [Impark's Vancouver listings](https://lots.impark.com/imp/en?latlng=49.275514%2C-123.111564) and [Advanced Parking at 510 Burrard](https://www.advancedparking.com/advanced-parking-burrard-st-lot-9113/). Advanced Parking lists $5.50 hourly and a $14.50 daily maximum before tax. The export has $5.01 per half-hour and a different day price. ParkIO holds the conflicting rate IDs for confirmation. Source data remain intact.

The [15-minute comparison](evidence/current/changed_15min.csv) replays 2,394 regular visits starting two minutes before each hour from 6 AM through midnight. Across 39 locations, 63 estimates decreased after eliminating duplicate units, including three comparisons across midnight. Eleven more visits at 510 Burrard moved to confirmation. The earlier calculator is preserved in `baseline/dec22` for this check.

## Where the drive ends

[The access review](evidence/current/approaches.csv) covers 250 facility references. Of these, 210 matched a normalized City or OpenStreetMap address in the local index. Four nearest indexed points were over 150 m from the listing. Three belonged to held or restricted records. The fourth was Parkwell Plaza. Address agreement alone cannot verify a driveway.

Nine mapped approaches changed street, including one previously unnamed segment. The [before and after list](evidence/current/approaches.json) identifies the changed sites. The app keeps the source record and uses a separate in-memory reference for two known pin conflicts.

- **Parkwell Plaza** uses the local mapped address for 655 Richards Street. The supplied pin was about 489 m away, near Howe. The app flags the address point for review. Confirm access and redevelopment status before travel.
- **The Post** uses the existing Hamilton Street approach for both parking products. [Upper](https://www.vancouverparking.preciseparklink.com/the-post-l5-l6) and [lower](https://www.vancouverparking.preciseparklink.com/the-post-p1-p2) operator listings identify Hamilton Street and contain conflicting numbers. Check the ramp and level.
- **510 Burrard** uses the named Hornby Street entrance. The mapped gap to the listed building pin is about 77 m. This gap is excluded from driving distance.
- **Seymour Street** serves off-street garages including [843 Seymour](https://vsoschoolofmusic.ca/contact/). A matching street name may now reach the named Seymour segments classified as trunk in this extract. Anonymous pins and unrelated streets retain the general highway exclusion. Six corroborated garage approaches require the matching named street within 80 m.
- **Remaining exceptions** include six wrong-street meter records and EasyPark 54 outside the destination gap limit. They remain excluded. The Fairmont Hotel Vancouver conditional offer has a different approach street from its building address. The app flags it for review.

The blue line measures a shortest mapped drive between road points. Dotted connectors are excluded. A pin and a destination can share the same road point. The app has no live navigation, traffic, temporary closure, pedestrian or gate telemetry.

## Verification

| Check | Result | Evidence |
| --- | --- | --- |
| Python regression suite | 77 passed, including all 56 prior tests unchanged | [Test log](evidence/current/tests.log) |
| Data integrity | 300 export checks passed. No SQLite foreign key or CSV discrepancies | [Data report](evidence/current/data.json) |
| Original tariff reference | 11,282 matched, including raw minute arithmetic | [Validation](evidence/current/PRICING_VALIDATION.csv) |
| Public meter handling | 69,550 checks over 535 screened records. All matched independent wide-table expectations | [Short stays](evidence/current/short_stays.json) |
| Facility boundaries | 28,469 cases at 128 locations. 20,718 estimates, 79 check-price results, 7,672 withheld. Zero invariant failures | [Lot checks](evidence/current/lot_checks.csv.gz) |
| Rankings and turns | 108 comparisons and 18 targeted turn cases passed | [Rankings](evidence/current/ranking.csv) and [turns](evidence/current/turn_routes.csv) |
| Returned map routes | 3,448 passed, 797 point matches checked, 93,157 junction transitions examined | [Spatial checks](evidence/current/spatial.json) and [routes](evidence/current/DISTANCE_VALIDATION.csv) |
| Expanded route comparison | 865,620 ordered pairs passed. 137,400 additional radius checks passed | [Summary](evidence/current/network/all_routes.json) and [pair receipts](evidence/current/network/routes.csv.gz) |
| Chromium | 17 existing and 30 added browser checks passed on desktop and emulated mobile layouts | [Map](evidence/current/browser.json) and [short visits](evidence/current/meter_browser.json) |
| Loopback HTTP | 500 benchmark requests, zero errors across five concurrency levels | [Measurements](evidence/current/performance.json) |

The expanded check starts with raw pins at all 1,170 source locations, 75 probes, three Expo address points and two corrected references. Eight test points were outside the boundary and three exceeded the 150 m pin limit. [Rejections](evidence/current/network/rejected_pins.json) include the reason. All source pins were accepted as origins. After including the matched destination points as starts and deduplicating, 1,260 origin positions were checked against 687 mapped endpoints representing 733 labels. The comparison includes same-point trips and both directions where applicable.

The independent SciPy solver uses a separate transition graph with the same source road geometry, weights and turn data. It checks distance, partial edges, path validity and direction. The endpoints are fixed for this comparison. It cannot validate every arbitrary GPS coordinate, current street access, omitted map restrictions or an operator's physical driveway. The earlier engineering report and the two CSVs at the top level of this audit folder remain archived for comparison. Current evidence is under `evidence/current`.

These are local consistency checks and targeted operator comparisons. The December 21 export has 5,481 rate rows, of which 5,472 lack validity dates. The road extract is dated December 19. No fresh citywide tariff import, payment transaction or physical drive was performed. The application remains a planning tool. Use the [reproduction guide](README.md) to rerun the checks.
