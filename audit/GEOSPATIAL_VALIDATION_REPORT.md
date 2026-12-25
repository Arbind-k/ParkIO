# Geospatial validation

> **December 22 archive.** For the December 23 build, see [pricing, route results and changes](PRICING_AND_ROUTES.md). New measurements are in `evidence/current`. The following report describes the earlier build.

**The revised engine found the shortest route on the supplied graph in all 3,384 sampled results.** The independent solver also agreed on 18 targeted U-turn challenges. Road matching and turn legality in the city remain subject to source accuracy.

## A pin, two endpoints and one drive

The Rogers Arena probe P01 selected Impark 1888 first by distance. The coordinate order below is latitude, longitude.

| Point | Latitude | Longitude | Meaning |
| --- | ---: | ---: | --- |
| Arena marker | 49.2779190 | −123.1090190 | Local landmark reference |
| Start road | 49.2783160 | −123.1094872 | Expo Boulevard, edge 10756 |
| End road | 49.2778713 | −123.1105441 | Expo Boulevard, edge 10764 |
| Lot marker | 49.2779830 | −123.1105720 | Operator pin |

The direct marker separation is **113.226 m**. Between road points the geodesic is 91.435 m and the mapped drive is **92.229 m**, displayed as **0.092 km**. Connector gaps of **55.769 m** and **12.589 m** are excluded. A drive can therefore be shorter than the marker separation without violating the triangle inequality. A drive materially shorter than the geodesic between its *actual road endpoints* is a defect. With 2 cm allowed for interpolation and coordinate precision, violations fell from 206 to zero. That tolerance is a numerical check, unrelated to real access accuracy.

## Methods

- Geographic inputs use WGS84 degrees. GeoJSON and coverage vertices store longitude first. Python graph points, API paths and browser inputs store latitude first. The legacy map transform is x = (longitude + 123.16) × 72,740 and y = (49.316 − latitude) × 111,220. The browser reverses it after removing screen offset and zoom. CSS pixel input is separate from backing-store density. Canvas line and marker positions were exercised in Chromium at device scale 2. The transform remains fixed for compatibility with stored path geometry.
- Original weights used spherical haversine distance with a 6,371,000 m radius. The revised local calculation uses the WGS84 semi-major axis 6,378,137 m and flattening 1/298.257223563. For midpoint latitude φ, set q = 1 − e² sin² φ and e² = f(2 − f). The north scale per radian is a(1 − e²)/q^(3/2), and the east scale is a cos φ/√q. Apply these to angular differences and take the Euclidean norm. This short-range approximation is local to Vancouver. Use a general geodesic library for other regions.
- The independent reference uses pyproj.Geod with WGS84 ellipsoid and inverse solutions. A 41 by 41 bounding grid covered −123.161508 to −123.097740 and 49.267981 to 49.315653 degrees. Of those points 895 lay in the polygon. Each anchors five seeded pairings and two 0.0001-degree axial probes. Seed 20261222. Totals include five zero pairs. Relative metrics omit zero distances. The edge check covers every stored segment. The path check sums WGS84 distances between consecutive returned vertices.
- The region is a buffered administrative envelope. Three source polygons reproduced the raw area geometry and buffered exterior with zero Hausdorff separation in degrees. The Main Street supplement is a MultiPoint. The builder's buffer is **0.00155 degrees**, roughly 113 m east-west and 172 m north-south. It is anisotropic. It can include water. The new strict predicate agrees with Shapely on 13,345 imported address and place candidates. Five exact boundary probes are consistently outside. Their result previously depended on the edge.
- Replay with `audit/scripts/spatial.py`. Values below are metres except the final percentage columns. Bias is app minus reference. Over and under counts use a ±1e−8 m numerical deadband.

| Measure | n | MAE | Median absolute | RMSE | p95 absolute | Max absolute | Bias | Over / under | Mean abs % | Max abs % |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Map projection both | 6,265 | 0.10465 | 0.053941 | 0.17794 | 0.41142 | 1.1018 | -0.023771 | 3828 / 2432 | 0.009448 | 0.0504 |
| Point separation before | 6,265 | 2.2223 | 1.1965 | 3.3789 | 7.4617 | 12.542 | -2.2223 | 0 / 6260 | 0.153 | 0.3043 |
| Point separation after | 6,265 | 1.6903e-05 | 1.8115e-06 | 3.8957e-05 | 9.3786e-05 | 0.00031149 | 1.6903e-05 | 4342 / 0 | 5.103e-07 | 5.269e-06 |
| Edge weights before | 24,780 | 0.041596 | 0.010988 | 0.096677 | 0.22141 | 1.4704 | -0.041596 | 0 / 24780 | 0.1715 | 0.3042 |
| Edge weights after | 24,780 | 7.0198e-10 | 2.8776e-10 | 2.6652e-08 | 1.4684e-09 | 4.1861e-06 | 3.7885e-10 | 23 / 0 | 6.639e-09 | 2.79e-07 |
| Returned paths before | 3,630 | 2.2442 | 1.7844 | 2.9595 | 5.9825 | 11.509 | -2.2442 | 3 / 3624 | 0.1678 | 8.073 |
| Returned paths after | 3,384 | 3.6952e-05 | 1.1819e-05 | 6.6526e-05 | 0.00014638 | 0.00032288 | -9.4462e-06 | 1548 / 1790 | 8.007e-06 | 0.0003006 |

The original maximum percentage for route geometry came from very short travel. Absolute errors and the separate display tolerance are more informative there. The largest final difference between raw drive metres and the rounded field was 0.49944 m. Solver disagreement on identical weights was at most 1.82 × 10⁻¹² m. This is a floating-point result and conveys no confidence about street positions.

## Road matching

The original ring search was not observed to miss a lower scored eligible segment. At completion of ring r, any unvisited cell was at least r cell widths away in the original metric. Nonnegative penalties made that original bound safe. Changing the metric called for an explicit new bound. The new algorithm scans all grid cells intersecting a conservative rectangle centered on the point. The query latitude converts the 150 or 80 m radius to independent x and y reaches. Every candidate segment occurs in every cell touched by its bounding box. A segment whose closest point is within the limit must occur in at least one queried cell. No heuristic stop is needed.

The nearest point is a clamped orthogonal projection in the query's local metric. The score adds 50 m for disagreement with the street hint, 14 m for a service road and 35 m for a named viaduct. The edge index breaks ties. These inherited weights are preferences, outside the travel calculation. The hard radius tests the actual geometric offset in the local projection before penalties. The exposed gap uses the midpoint metric. All 797 corrected checks agreed with an exhaustive, independently vectorized search over all eligible road segments using PROJ differentials. The original had zero failures in 802 checks under its own metric. Ties tolerate 0.00001 m in score and 1e−7 of the segment fraction. The exhaustive test shares street normalization and weights. It proves the lookup behaves as specified.

| Signal | Evidence | Operational decision |
| --- | --- | --- |
| Raw nearest vs weighted match | 90 final matches were over 1 mm farther than the nearest candidate. 19 hint/road mismatches remained among the checks. | Keep explicit access preferences, expose the street, warn on disagreement and withhold mismatched meters. Review the individual records in `snaps.csv`. |
| Parking | Original 95th percentile near 41.4 m. Three candidates exceeded 70 m, two around 73–74 m, then easy-54 at 116 m. | Replace 180 m with 80 m. This separates the largest outlier. A 40 m caution is near the distribution's upper tail. |
| Origin | Named BC Place roughly 106 m, English Bay 116 m, Pacific Centre 123 m and a Science World point 130 m. Two marginal probes at 160–162 m had no reliable road context. | Replace 550 m with 150 m. Return 422 beyond the limit. The named Stanley Park area point can use 250 m with a prominent warning. A dropped pin at the identical point is rejected. |
| Ambiguity | 482 normalized City labels repeat. Of these, 66 span over 42 m and nine span over 150 m. | Keep the existing 42 m co-location tolerance. Surface material spread. Require choice for widely separated points. |

The cutoffs are engineering judgements from this snapshot. The sample does not identify an optimal street threshold. Among 64 accepted requests, the median excluded start gap was 18.32 m. Sixteen exceeded 40 m. Hints and distance cannot establish the correct curb, direction, level, tunnel, private driveway, rail crossing, divided-road access, water crossing or building side. The graph lacks a complete barrier and elevation model. Its builder removes many access-restricted ways and non-car classes, but source omissions and incorrect tags survive. Do not add either straight connector to driving distance.

## Independent route checks

The road asset contains 22,446 vertices, 24,780 positive-length segments and 42,759 directed arcs. Of those segments 17,979 allow both directions and 6,801 are forward one-way. No duplicated directed node pairs were found. The graph before turn constraints is one strongly connected component. The builder discards disconnected islands. Turn constraints or a finite radius can still make parking unreachable.

The reference reads the raw direction masks and turn records. It materializes a state for every completed directed arc, then creates every allowed transition and solves with SciPy sparse directed Dijkstra. It runs to completion without ParkIO's distance pruning. Each permitted initial direction starts with a separately costed partial arc. A vertex start can take any legal outgoing direction. Terminal partial costs are minimized over every compatible incoming state. Direct travel on the same segment competes with returns through the graph. The calculation shares only the supplied graph, endpoints, weights and defined policy with the production solver. It never calls the production turn predicate to derive expected values.

Every witness was checked for endpoint equality, direction, continuity, encoded turns, length from partial and full arcs, traversal radius, shortest cost within 1e−6 m and display rounding within half a metre. The audit decodes the parent chain and verifies that each interior vertex matches the polyline. Synthetic tests separately exercise reverse-only segments, competing incoming states, one-way loops, dead ends, disconnected networks, exact budgets, direction masks and mandatory turns.

| Scope | Before | After |
| --- | ---: | ---: |
| Pin probes | 75 | 75 |
| Accepted / rejected | 69 / 6 | 64 / 11 |
| Accepted requests with at least 5 paid options | 69 | 64 |
| Paid route rows / distinct coordinate and parking ID pairs | 1,380 / 1,340 | 1,280 / 1,260 |
| Conditional benefit paths | 882 | 827 |
| Tip paths | 1,368 | 1,277 |
| Total paths / distinct coordinate and ID pairs | 3,630 / 3,449 | 3,384 / 3,260 |
| Sampled shortest-path or witness failures | 0 | 0 |
| Mismatched junction transitions / 93,157 | 18 | 0 |
| Failed targeted routes across those transitions | 18 of 18 | 0 of 18 |

The pins include all requested landmark areas, both Convention Centre wings and both Science World choices, named intersections on Robson, Granville and Burrard, civic and service-road probes, boundary points and three outside locations. The 64 accepted queries represent 63 distinct coordinate pairs. Each daytime query requested up to 20 rows per group, a 60-minute stay, nearest sort and 6 km cutoff. Tips and offers count as route geometry only. The separate paid-only sample exceeds 1,000 distinct pairs. Baseline and corrected populations differ where the new limits reject a pin.

### Two high-value cases

1. **Prohibited turns.** The first 3,630 baseline paths missed all 18 distinct-way violations. The independent transition scan exposed them. Midpoints of both affected arcs at each junction forced the issue. At node 6422 the old unpermitted shortcut cut about 697 m from the modeled distance. All corrected routes agree with the independent solver. Several challenges lie in the surrounding routing buffer. They do not imply observed customer trips.
2. **Vancouver Aquarium → PP16.** P17-paid-20 has a snapped chord of 83.77 m and drive of 3,343.21 m. Both endpoints lie on one-way Avison Way. The reconstructed path includes Stanley Park Drive and Pipeline Road to reach the upstream point. Both solvers agree. Validate that loop and any missing lot access with an on-site check before recommending it.

## Product interpretation and external verification

A destination-oriented search should distinguish four measures. Straight-line separation is available for geographic context. The current drive starts at the chosen marker. Driving from a separate live position requires another origin and explicit user intent. Walking from parking to the destination requires pedestrian entrances and a separate connected sidewalk, crossing and path network, with accessibility, closures and direction rules. Use the exit appropriate for each lot. Until then, return no walking distance. Keep the existing field definitions for clients.

Testing was limited to local ParkIO data. There was no external route API call, matched independent street extract, GPS trace or operator entrance survey. For a future check, record dated, permitted car access endpoints, road closures, turn controls and entrance side. Align network vintage and shortest-length objective, compare edge sequences first, then compute both polylines with WGS84. Treat fastest-time routing as a different experiment. Keep disagreements and investigate any forbidden turn or misplaced entrance before using aggregate distance error.

The detailed files are [DISTANCE_VALIDATION.csv](DISTANCE_VALIDATION.csv), [pins](evidence/after/pins.csv), [all matches](evidence/after/snaps.csv), [targeted routes](evidence/after/turn_routes.csv) and [full-precision statistics](evidence/after/spatial.json). The baseline counterparts are in `evidence/before`.
