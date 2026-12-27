# Ranking and geographic measurements

## How the planner chooses a stop

1. Resolve the destination, validate the entire stay and screen access, tariffs, radius, filters and applicable calendar overrides. The local graph must connect the destination side to parking within the mapped driving limit.
2. Score **all** priced candidates before display cutoffs. Unknown totals are always last and never earn awards. Sites with limited access, unclear hours or known extra tax are marked for verification and cannot earn awards or contribute to savings or the price map. They may still appear in an explicit price or distance sort. A badge is relative to the snapshot and the active filters.
3. **Closest** minimizes unrounded straight-line metres, then CAD total, then stable ID. **Cheapest** minimizes total, then straight-line metres, then ID. **Best Value** prefers comparable entries, then descending utility, then the Cheapest tie order. Walk and drive sorts use their respective unrounded lengths, then the Cheapest tie order.
4. Retain category winners when grouping normalized addresses. An address can appear twice when two distinct listings there win different categories. Multiple badges for a single ID share one card. Return eight stops by default with previous and next controls. Awards outside the page can be selected directly.

## Weights and utility

| Profile | Cost | Walk | Availability | Drive |
| --- | ---: | ---: | ---: | ---: |
| Balanced | 35 | 25 | 25 | 15 |
| Save Money | 70 | 15 | 10 | 5 |
| Minimize Walking | 15 | 70 | 10 | 5 |
| Minimize Driving | 15 | 10 | 5 | 70 |

Custom values are 0–100. Normalize the active weights over components present anywhere in the priced set. When that sum is zero, repeat with Balanced. With no usable inputs the score is zero. A missing value at a single site contributes zero without changing that site's denominator. No verified occupancy probability is available. The default search also lacks a driving origin, leaving **35/60 cost and 25/60 walk**.

For a nonnegative cost or distance/time input `x` the utility is `s / (s + x)`. The half-utility scales are CAD 6, six walking minutes and 1,500 mapped driving metres. These are configurable design choices in `backend/ranking.py`. Fixed scales give full utility to zero, decrease monotonically and keep a single outlier from rescaling other quotes. The score is the sum of effective weight times utility. The reserved availability term accepts only a validated probability in [0, 1]. Drive minutes are reserved for a future routing source. Current planner calls explicitly use distance from a separately supplied driver location, with no assumed speed or traffic.

Savings subtract the selected total from the closest comparable estimate for the same query, using decimal arithmetic. Show a positive price difference and only describe extra walking if both estimates exist. The December 28 Rogers Arena example saves an estimated $3 for two extra minutes. The separate $19 versus $5 case lives only in a test. A mid-visit restriction removes the cheaper choice and the $14 claim.

## Distances and map

- Coordinates are WGS84 latitude then longitude. GeoJSON files reverse this order. Straight-line distance uses midpoint WGS84 east and north scales. The canvas projection exists only for display. Radius comparison precedes rounding and includes a one-representable-step allowance for the km-to-m conversion.
- Value, nearest and cheapest use straight-line radius. Walk uses estimated path length. Drive uses the directed path from the destination pin. Driver-origin ranking does not change this definition. Distances can differ substantially near viaducts and one-way streets.
- Driving search accounts for partial edges, one-way directions and supported junction turn restrictions. General pin and parking road-match limits are 150 m and 80 m respectively. The named Stanley Park area has a 250 m exception. Dotted gaps are excluded. A road match is an approximation of access.
- Walking search runs a multi-source Dijkstra on selected street classes in both directions, omitting motorways, ramps and named viaducts or tunnels. Estimated access gaps count toward walks. Time rounds up at 80 m/min. A walk limit tests unrounded metres. An unavailable route remains unavailable. No sidewalk, accessibility or crossing guarantee is possible.
- Positive prices are grouped using tied midranks, `(count below + half the tie count) / count positive`. Low and high thresholds are one third and two thirds. A zero fee has its own status. Unknowns are grey. The price layer displays an actual observation at the middle rank of each occupied cell, using the upper observation for even samples. Blank space carries no estimate. Area tables average the two middle prices for even counts. No colour encodes demand or occupancy.
- Same-site alternatives cover −60, −30, −15, 0, +15, +30, +60 and +120 minutes plus listed rate starts from one hour earlier to six hours later. Invalid times and already-past options for an upcoming trip are omitted. An unsupported stay or price becomes a dash. The separate 10 PM suggestion can find different meters.
