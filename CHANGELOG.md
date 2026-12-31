# Changes on December 30, 2026

## Map and results

- Reorganised search around the destination, arrival and stay. Moved the radius, walking limits, parking type, clearance and event settings into Filters.
- Made full-stay estimates, walking distance, cautions and directions visible together. Added direct bookmarks and an explicit distinction between savings here and nearby.
- Updated price markers, route lines, physical anchor dots, map layers and dark mode. Reduced the work needed to draw the blurred background around downtown.
- Added a mobile navigation bar, a three-position sheet with drag and keyboard controls, and a side-by-side view for short landscape displays. Corrected camera movement when finding a parked vehicle during a sheet resize.

## Saved data and verification

- Separated saved parking, favourite destinations and recent searches. Updated the timer and made browser reminder limits visible.
- Added optional VS Code tasks, repeatable screenshots, responsive assertions and 16 frozen search comparisons. Aligned two outdated Python expectations and the browser paging check with the supplied application. The data and runtime Python files are unchanged.
- See [the redesign report](UI_REDESIGN_REPORT.md) for measurements and limitations. The December 26 notes below are historical.

# Changes on December 26, 2026

This update builds on the supplied ParkIO archive. See [the earlier audit changelog](audit/CHANGELOG.md) for previous work.

## Search and pricing

- Added opt-in planner results with Best Value, Cheapest and Closest awards, transparent comparisons, full-set ranking, grouped counts and paging. Retained detailed and compact API defaults.
- Added whole-stay budget, walking distance and time, parking type, clearance, listed all-day access, priced-only and meter payment filters. Added separate driver distances, four presets and adjustable preferences.
- Kept the tariff engine and underlying exports intact. Added interval checks, zone-aware boundary validation, stale-clock support, cost breakdowns, event-calendar handling, later-arrival comparisons and a small route cache.
- Corrected the inclusive radius round trip at the floating-point boundary. Added the Orpheum Theatre alias and kept Convention Centre wings distinct.

## Interface and privacy

- Updated the existing canvas and card list with relative price markers, selected routes, grouped price samples, an area comparison, responsive sheet, collapsible sidebar and dark theme.
- Added explicit geolocation, navigation choices, local favourites, recent trips, validated sharing, personal parking timers, opt-in reminders and completed-session analytics.
- Retained attributed community leads. Added private structured reports, optional local Tesseract extraction and a conservative typed sign comparison.
- Added offline occupancy intake and evaluation guards. No live score, shared reporting backend or external calendar was activated.

## Evidence

Added tests, browser journeys, original responses, screenshots, measurements, reconciliation and a guarded branch transfer tool. Review [the report](ParkIO_Upgrade_Report.md) for measured trade-offs and pending work.
