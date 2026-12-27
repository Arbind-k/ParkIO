# Rules for displaying a parking estimate

## Who and where

The ordinary search is for an ordinary passenger car. A listing represents a place or block. It cannot establish a vacant stall, legal permission or a guaranteed transaction. Verify the sign, vehicle limits, payment channel, posted fees, entrance and exit rules at the site.

- The source must allow meter estimation or short-stay manual comparison. Held or restricted meters, special-use stalls, unresolved street matches, closures and unsupported products stay out of ordinary recommendations. Customer benefits require eligibility. Community reports never authorize a waiver.
- The engine checks the occupied interval as **[arrival, departure)**. It considers the previous evening's spillover and the next day. A closure beginning exactly at departure does not overlap. Adjacent open intervals can cover a stay. Gates, maximum durations and effective dates apply even if a paid product extends longer. Unknown weekdays and incomplete notes require confirmation. The existing conservative screen excludes meters carrying restrictions even outside a possible restriction window.
- Enter a Vancouver local minute or an ISO time with an offset. Offset inputs convert before eligibility. `America/Vancouver` is authoritative. The engine rejects skipped or repeated local endpoints and offset-changing stays. For a stale zone database it first tries updated `tzdata`, then warns and derives the snapshot's post-transition offset from Vancouver's summer rule. Browser timers use the server's offset table for this export.
- The final occupied minute must fall in 2026 or 2027. One to 1,440 minutes are supported, including cross-midnight visits. Multi-day passes are not automatically offered. For example, the longer product at i1260 lacks safe overnight access through its 07:00–23:00 gate. A tariff alone cannot establish permission to leave the car.
- The holiday override applies to the arrival date. Other dates use the local calendar. Individual operator observance may differ. A manual event search withholds ordinary prices at affected sites. A calendar warning alone never raises a price.

## Money and evidence

Meter billing intersects each occupied portion with the applicable rate bands, including 09:00, 18:00, 22:00 and midnight. Cent-minute arithmetic is rounded half up for the total. A continuous paid interval below five minutes or below CAD 1.00 is held for checkout confirmation. This is a conservative display threshold. Consecutive evening and daytime bands can form a single payment. A waiver separates payments.

A zero budget admits only a documented full-stay meter waiver. **Under** is strictly less than the threshold. **Up to** includes the threshold. Both exclude unknown totals and known extra tax whose amount is not supported. Unknown equipment fees, taxes and holiday overrides can change the actual payment. An unsupported price stays null.

Facility pricing preserves started units, flat rates, progressive bands, applicable passes, early birds, caps, gate hours and product-specific conditions. Cap-only records do not supply missing hourly rates. Withhold conflicting totals. Use the approved 2027 Park Board exceptions in the export and keep unresolved products on hold. Applied discounts are already included. The optional timing chart reprices the same duration and location, including intervening restrictions and budget tests. A proposed alternative changes the search only after selection.

## Vehicle and site evidence

Use a single documented clearance when one can be extracted unambiguously. One inch equals 0.0254 m. An exact equality passes the numeric filter. Leave a safety margin for cargo and ramps. Multiple entrances, unknown limits and conflicting heights do not match the height filter. Review propane, weight and large vehicle restrictions in access notes. A height match alone is insufficient.

The site filter uses the export's public access and private property evidence together. It does not certify title to stalls. Named parkades use explicit parkade wording or evidence. The all-day filter requires an explicit public access schedule. A 24-hour tariff or a hotel guest entrance is insufficient. Only documented credit-card meters match that filter. See [inventory limitations](DATA_DICTIONARY.md).

## Saved visits

**Park here** requests the current Vancouver-minute quote using the same trip constraints. It preserves the current comparison when the selected listing is still found. Missing quotes allow a personal timer with an unknown total. A changed duration clears the estimate and savings. Reminders compare absolute times and deduplicate elapsed thresholds. They require an open page and can be late after sleep.

Only a completed session enters history. Positive differences against the closest comparable estimate at check-in are summed separately from estimated costs and user-entered actual payments. This is a sum of estimated savings opportunities taken, with no deduction for more expensive choices. Estimates use the planned stay. Recorded duration uses elapsed time. Monthly groups use Vancouver start dates. Missing amounts are omitted from averages. Deleting an unfinished timer records no spending.
