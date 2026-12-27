# ParkIO parking search

Search by venue, address, intersection or map pin in downtown Vancouver. The map uses the [planner API](../API_DOCUMENTATION.md) and shows eight grouped stops per page. The compact and detailed contracts remain available. Each price estimates the full stay in CAD. The local dataset has no live vacancies.

## Run on a Mac

1. Put the whole `backend` folder in the ParkIO repository, beside `ParkIO_Cleaned_Data` and `data`. Keep `backend/assets` and the full cleaned data folder intact.
2. In VS Code, open the ParkIO folder and choose **Terminal → New Terminal**. Run the following from that folder.

```sh
python3 -m backend
```

3. Open [the parking map](http://127.0.0.1:8000). Leave the terminal open. Press Control+C to stop.

Use Python 3.12 with the standard time zone database to reproduce the audited environment. The server needs no third-party Python packages, map keys, network connection or database setup. For a busy port, run `python3 -m backend --port 8080` and open [port 8080](http://127.0.0.1:8080). To use an external copy of the export, pass `--data-root "/path/to/ParkIO_Cleaned_Data"`.

**Using the map.** Select the search field to try BC Place or Rogers Arena. Type another destination, tap the map or drag the coral pin. Changing the arrival, stay, radius or event setting recalculates the shortlist. Select a price marker or a result to highlight the same location on the map. Each row includes a walk estimate to your destination. The walking icon opens Google Maps with both endpoints filled in. Use the chevron for charges, distances, payment zone, entrance and applicable discounts. **Directions** opens the internal route choices and external navigation links. The information button shows the snapshot date and processing time.

Keep the unauthenticated server on loopback. The audit uses Python 3.12. See the [repository guide](../README.md) for reproducible setup, troubleshooting and the evidence suite.

## Original compact contract

For the original shortlist send `"view": "compact"` to `POST /api/search`. Older integrations can omit `view` to keep the original detailed response.

```json
{
  "view": "compact",
  "address": "BC Place",
  "arrival": "2026-12-25T21:45",
  "duration_minutes": 120,
  "radius_km": 1.5,
  "sort": "nearest",
  "event": "unknown"
}
```

- **Nearest to pin** (`nearest`, the compact default) uses straight-line distance to the actual destination, with lower totals breaking distance ties. **Lowest total** (`cheapest`) compares the requested stay price, then proximity. Both apply the radius around the destination. Listings still need a mapped road connection within the network search limit of 12 km. The list also shows the estimated walk, which can be longer than this radius.
- **Shortest walk** (`walk`) filters and sorts all eligible options by the estimated walk to the pin before selecting the top results. The distance control becomes **Max walk**. Ties use price. Unknown walks are excluded from this sort.
- **Shortest drive** (`drive`) uses the original mapped driving distance from a road near the destination, including one-way rules. In this mode the distance filter becomes a maximum drive. Dotted gaps are excluded from road lengths. The destination is a reference point, not a separate driver GPS location.
- `options` contains distinct parking addresses or blocks, up to five `paid` and two `waived`. The API sorts unrounded distances and returns kilometres to two decimal places. The UI formats money to cents. The planner also provides metres for short distances. Smaller `limit` values reduce each group. Higher values never expand these caps.
- If no stay total can be calculated, eligible unconfirmed listings may appear as `confirm` in distance order. The amount is null and the page says **Check price**. The tips panel groups up to five nearby Reddit reports separately from up to five other offers, reports or event rates. There are no empty category tabs.
- An applied discount is included in the quoted total. A later start uses a separate calculation for the same duration. The **Try** control changes the arrival and reruns the whole search. During the half-hour before 10 PM, `free_later` appears only if at least one eligible meter has a waiver for the full shifted stay. Never assume a future waiver applies earlier. Confirm signs, payment terms and event restrictions on site.
- `calculation_ms` measures backend search processing only. It does not represent travel time, queue time or loading time.

## Walking and community tips

- Each compact option has `walk.distance_km`, `walk.minutes` and a street `walk.path` from parking toward the destination. The walk includes the two dotted access gaps. Kilometres are rounded after ranking. Minutes round up using 80 metres per minute. On a missing route the response has `walk.basis = "unavailable"` and a directions link, without a guessed distance. The other sorts keep showing the space.
- This is a planning estimate from the existing local street network. The model follows streets in either direction, ignores vehicle turn rules, and excludes major ramps, motorways, trunks and named viaducts or tunnels. It cannot verify sidewalks, pedestrian permission, crossings, stairs, closures or entrance locations. For the BC Place and Rogers Arena centre pins the calculation compares nearby street approaches. Drop the pin at your gate for a more specific estimate. Use pedestrian directions for navigation.
- A `reddit` entry links to a saved discussion, with a correction or conditions where known. The app also checks for a local match to [a fan’s Keefer Street suggestion](https://www.reddit.com/r/CFL/comments/1grm2by/). There is no live Reddit feed. No post supplies a ranked price. The comparison button uses a full-stay estimate for the same facility, including only comparable tax labels. A reported waiver remains conditional. Check registration, purchase, expiry and event rules.
- Nearby reports can appear even when no meter has a waiver. Empty sections are hidden. Use `include_tips: false` to omit both tip lists. A web link to search Reddit can appear when there are no saved Reddit reports.
- The server computes estimates offline. Following a [walking directions link](https://developers.google.com/maps/documentation/urls/get-started) sends the two coordinates to Google Maps. Source links and Reddit search also open external sites only on request.

## Detailed API and billing contract

The remaining API examples describe the original response with `view` omitted.

- `driving_km` retains the original road-only definition, rounded to the nearest metre. `drive_m` carries that same result to six decimals. The routing algorithm compares unrounded distances. `straight_line_m` measures the geographic pin to the listing coordinate.
- Coordinates in `origin.road_point`, `access_point` and `road_path` are latitude first. The first and last vertices equal the two matching points. `origin.snap_distance_m` and `destination_snap_m` are excluded gaps. Confidence is either `approximate` or `review`. An entrance coordinate remains inferred even at zero gap.
- General pin limit 150 m, parking limit 80 m. The broad named Stanley Park search allows 250 m and carries a warning for the current area point. Six street mismatches are withheld among 535 source-screened meters. Health exposes that distinction. Multiple City points can expose `address_spread_m` or trigger a 409.
- `price_status` is `estimate` or `unknown`. Suggestions and benefits retain their own terms. An explicit daily maximum can lower priced bands inside its tariff day. Applied daily limits expose `cap_rate_id` and the original line amount. Conflicting equal-priority tariffs are withheld. A 24-hour pass must cover all occupied dates.
- Use whole-minute inputs. Nonzero seconds, duplicate JSON members, invalid offset minutes and stays ending at or crossing the missing spring hour are rejected. This original response supplies no pedestrian graph or separate driver origin.

## Short payments and timing

- A calculated cost in `meter_estimate` is raw arithmetic for audit use. The public search uses `meter_quote`. A continuous payment under 5 minutes or CAD 1.00 moves to `check_price`. The test uses unrounded cent-minutes. Consecutive rates combine at 18:00. An off-hours waiver separates evening and morning charges. This conservative choice is configurable in `pricing.py`. Equipment and app-specific checkout rules are unknown in this export.
- For a withheld meter quote, `estimated_total_cad` and paid `breakdown[].amount_cad` are null. Waived minutes retain an explicit zero. `meter_payment` gives the paid duration and confirmation status. A lot with conflicting published rates also uses `check_price`, with `price_basis=conflicting_rates`. Never coerce null to zero. These rows retain mapped access, and cannot win a price ranking.
- `free_later` is null or an object with `wait_minutes`, Vancouver-local `arrival` and `departure`, a deduplicated `count`, up to three distinct block `examples` and a `warning`. During the 30 minutes before 22:00 the engine checks the same duration, radius, pin, restrictions and calendar. It only suggests meters with a verified waiver in the export for the whole shifted interval. Send a new search with that arrival to get the routes. No delayed stay is counted as free now.
- Facility lines include `stay_minutes`, `billed_minutes` and `billing_unit_minutes`. Null unit fields represent a flat amount, cap or pass. Buying a longer unit never extends gate hours. A change to a maximum alone can preserve an uninterrupted ticket. Genuinely different tariff windows are evaluated separately. Check the operator’s treatment at boundaries.
- A result with `access_note` uses a reviewed approximate approach point. The interface displays the street and warning. The original location coordinates stay in the export. See [reviewed approaches](../audit/evidence/current/approaches.csv).

## Connect another map

Send a request once the user has dropped a marker or selected a destination. Use the actual latitude and longitude for a pin. A submitted address goes in the separate `address` field. Use the page and API on the same origin or proxy `/api` to this service.

```js
async function findParking(location, arrival, durationMinutes) {
  const res = await fetch("/api/search", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      ...location,
      arrival,
      duration_minutes: durationMinutes,
      radius_km: 1.5,
      sort: "cheapest",
      limit: 5,
      event: "unknown",
      include_tips: true
    })
  })
  const data = await res.json()
  if (!res.ok) throw Object.assign(new Error(data.error), { choices: data.suggestions })
  return data
}

// Run in an async function or a module.
const byPin = await findParking({ latitude: 49.281063, longitude: -123.1242888 }, "2026-12-22T10:00", 120)
const byName = await findParking({ address: "Rogers Arena" }, "2026-12-22T10:00", 120)
console.log(byPin.best.nearest_paid, byName.best.cheapest_paid)
```

For a terminal check, run this in a second tab while the server is running.

```sh
curl -s http://127.0.0.1:8000/api/search \
  -H 'Content-Type: application/json' \
  -d '{"address":"Rogers Arena","arrival":"2026-12-22T10:00","duration_minutes":120,"limit":1}' \
  | python3 -m json.tool
```

### Endpoints

| Method and path | Purpose |
| --- | --- |
| `POST /api/search` | Search from one address or coordinate pair. Maximum JSON body size is 16 KiB. |
| `GET /api/suggest?q=605%20Expo` | Local civic addresses, named places and intersections, up to seven matches. Use coordinates to disambiguate identical names. |
| `GET /api/health` | Coverage counts, data dates, current Vancouver time and defaults. |
| `GET /api/map` | Local outlines and labels for the included canvas map. |

| Request field | Meaning and default |
| --- | --- |
| `address` | Place, intersection or address with 2–180 characters. Omit this for pins. |
| `latitude`, `longitude` | Numeric WGS84 pin coordinates. Also accepts `lat` and one of `lng` or `lon`. |
| `arrival` | Vancouver local ISO date and time, or an offset timestamp. Defaults to the current Vancouver minute. |
| `duration_minutes` | Integer 1–1440. Defaults to 120. |
| `radius_km` | Maximum road distance from the pin, 0.01–12. Defaults to 1.5. |
| `limit` | Number of rows per group, 1–20. Defaults to 5. |
| `sort` | `cheapest` by stay total with road distance breaking ties, or `nearest` by road distance. |
| `event` | `unknown` by default. `regular` and `unknown` compare regular tariffs with event warnings. `event` withholds affected ordinary estimates and separates published event fees. No live event calendar. |
| `holiday` | Optional Boolean override for the start date. Otherwise uses BC statutory dates. Operator calendars may differ. |
| `include_tips` | Boolean, defaults to true. |

Bad input returns an error and a list of suggestions. Status 400 covers invalid fields and dates, 404 indicates no matching address, 409 indicates multiple matches and 422 indicates a pin outside coverage or too far from the road graph. A valid search with no matching parking returns 200 with empty arrays and a notice.

### Displaying the results

- `best.nearest_no_meter_fee`, `best.nearest_paid` and `best.cheapest_paid` are selected before truncation. Each can be null. `counts` covers all results within the requested drive.
- `paid` contains estimated whole-stay prices, a charge breakdown, the applicable schedule or tariffs, warnings and discounts when supported. `cheaper_starts_today` reprices the same duration at later published band starts. It never changes the requested arrival or the price used for sorting.
- `no_meter_fee` requires a screened meter and an explicit zero charge for the full stay. Check local signs. A meter waiver alone gives no permission to park.
- `conditional_free` describes customer, registration or loyalty benefits whose published dates, times and limits could fit. Read `eligibility` and `conditions`. `if_qualified_cad` is zero while `estimated_total_cad` remains null. Eligibility, unlisted hours and unspecified limits need confirmation.
- `community_tips` contains location-specific local and Reddit leads, including corrections. Display `reported_terms`, `review`, `source_url` and `cross_check` together. These leads never enter the price ranking. The service reads the saved research and makes no live Reddit requests.
- `event_rates` presents reported prices or ranges separately. An unknown price remains unknown.
- Each result has an `address`, coordinates, `driving_km`, a `road_path` of ordered **[latitude, longitude]** pairs and a map link. Lot records can provide `entrance`, `lot_number` and `payment_zone`. Meter addresses describe a block with a side where recorded. `nearby_address` is an approximate civic reference within 100 m where available. Park stations use the station name and map pin. A dropped pin can also have `origin.nearby_address`. Use the route endpoint and posted entrance instructions for access.

## Data and assumptions

The audit used the supplied local repository and verified the cleaned export byte for byte. The December 21, 2026 export contains 1,170 location records including 920 meters and 250 facility references. Each record can represent more than one bay. The engine reads files from `ParkIO_Cleaned_Data` on startup. It leaves the older `data` folder unchanged.

- Join locations, hours, restrictions, meters and rates from `01_Cleaned_Data` using `location_id`. Of 535 screened meter references, 529 also pass the current street-match filter before deduplication. The 535 off-hours entries in `free_parking.csv` and 14 separate offer rows in `conditional_offers.csv` cover all conditional free records without counting the offers twice. This dataset certifies no unrestricted free parking.
- Repeated identical meter coordinates, zone, direction and total are collapsed. Manual facility comparisons use public or limited-public products with calculable terms. Held, special-access and ambiguous prices are excluded from the ordinary ranking. Benefit terms may still appear under Offers. Nearby tips come from `05_Manual_Review/research_leads.csv` only when a location can be identified.
- Meter billing uses overlap minutes across 09:00, 18:00, 22:00 and midnight. The raw total rounds half up to the nearest cent. The public response then applies the confirmation rules above. A change at 18:00 does not automatically extend a daytime limit. Garages use started billing units where appropriate, published flat charges, supported maximums and qualifying early-bird or pass products. A cap alone is insufficient to calculate an hourly price. Incomplete deals can appear as notes. Confirm taxes, app fees, posted restrictions, gate changes and event rates.
- `clock.py` holds local access schedules interpreted from this export. `search.py` has street preferences for entrances with abbreviated directions. Review these when replacing the data. The supported period is 2026–2027, excluding stays crossing the March 2026 clock change. The current engine uses America/Vancouver zone rules and a compatibility path for older host clocks. Supported approved Park Board prices come from `07_Historical_Data/park_board_2027.csv` for Stanley Park and lot 65. Unresolved 2027 lot 63 tariffs are withheld. Other undated rates use the snapshot, so future and historical searches remain illustrative.
- Street search covers the downtown peninsula, Stanley Park and the Main Street edge of False Creek, with a small boundary buffer. The local address index can miss buildings. Drop a pin when a lookup fails.
- A directed shortest-distance search uses one-way roads, segment lengths, partial first and last segments and mapped turn restrictions at individual junctions. It measures from a road near the pin to a road near the parking point, generally preferring a named entrance. The blue line is the modeled drive. Dotted connectors to buildings are excluded. Distances are estimates. A snap can land on the wrong frontage or level. The model omits some access roads, multi-road turn rules, conditional restrictions, temporary closures, stall manoeuvres and traffic. It provides no travel time, navigation guarantee or live vacancy data.

## Tests

Run from the ParkIO root with the full cleaned export.

```sh
python3 -m unittest discover -s backend/tests -v
```

Run just the compact map checks with `python3 -m unittest discover -s backend/tests -p test_shortlist.py -v` and `python3 -m unittest discover -s backend/tests -p test_walk.py -v`. See [the December 23 review](../audit/PRICING_AND_ROUTES.md) for repeatable pricing, map and browser checks. The original tests compare 10,700 guide billing cases for screened meters after cent rounding and 16 facility scenarios from `04_Validation/pricing_test_results.csv`. The arithmetic comparison deliberately bypasses stay limits to match the guide's isolated calculation. API calls always apply limits. Other tests cover actual restrictions, timing alternatives, one-way detours, blocked turns, route lengths, address matching, overnight transitions, separate tip and offer groups, ranking and HTTP errors.

## Map data and optional refresh

The included assets run as-is. Code is under the repository MIT licence. The data files retain their respective licences.

- `backend/assets/roads.json.gz` contains a derived local road graph and place index, © [OpenStreetMap contributors](https://www.openstreetmap.org/copyright), made available under the [Open Database Licence 1.0](https://opendatacommons.org/licenses/odbl/1-0/). Source extract dated December 19, 2026 from [BBBike Vancouver](https://download.bbbike.org/osm/bbbike/Vancouver/). The gzipped JSON itself is the machine-readable derived database. Coordinates use latitude then longitude. Each edge stores the node indexes, direction mask (1 forward, 2 reverse, 3 both), way ID, name and road class. Keep attribution visible on derived maps.
- `backend/assets/city.json.gz` contains address points, intersections, clipped street and land outlines and labels. Contains information licensed under the [Open Government Licence – Vancouver](https://opendata.vancouver.ca/pages/licence/). The parking export terms and provenance are in the repository's `ParkIO_Cleaned_Data/README.md` and `06_Documentation` directory.

For a refresh, use a separate Python environment with `osmium` and `shapely`. Run `python3 backend/tools/build_roads.py /path/to/Vancouver.osm.pbf` with the [Vancouver extract](https://download.bbbike.org/osm/bbbike/Vancouver/Vancouver.osm.pbf). Run `python3 backend/tools/build_city.py /path/to/city-exports` with [City open data](https://opendata.vancouver.ca/) exports saved under their dataset names without extensions. Use GeoJSON for `property-addresses`, `block-outlines`, `parks-polygon-representation`, `public-streets`, `non-city-streets` and JSON for `street-intersections`. Restart the server and review the regression tests after refreshing.
