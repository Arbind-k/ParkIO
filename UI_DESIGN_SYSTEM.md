# ParkIO interface guide

A driver comparing two options needs to see the address, full-stay estimate and walk before opening details. Keep **Get directions** next to that information. Make the date, duration and any material warning visible before a parking decision.

## Foundations

Use the existing CSS custom properties in `backend/static/style.css`. Component and responsive rules live in `planner.css`. The local canvas uses the same visual language, with separate colours for street context, prices and routes.

| Role | Light | Dark | Use |
| --- | --- | --- | --- |
| Page | `#F7F8FA` | `#0B1014` | Behind cards |
| Sidebar | `#FFFFFF` | `#11181D` | Search, navigation and filters |
| Panel | `#FFFFFF` | `#182126` | Results and dialogs |
| Text | `#111827` | `#F8FAFC` | Price, address, controls |
| Secondary | `#526174` | `#AFBDCC` | Supporting descriptions |
| Main action | `#006B54` | `#34D399` | Directions, search and form submission |
| Action text | `#FFFFFF` | `#06261E` | Text and icons on filled actions |
| Selection | `#ECFDF5` | `#123B32` | Active result or choice |
| Warning | `#99500A` | `#FFCA7A` | Restrictions and timer warnings |
| Keyboard focus | `#196ACF` | `#8CC5FF` | 3 px visible outline |

The system font stack uses local platform fonts. Use 24 px for the main heading, 22 px for a dialog title, 16–17 px for locations and section headings, 21–23 px for a card price, 14–16 px for body copy and 12–14 px for supporting text. Time and price values use tabular numerals where space matters. Use 4 px spacing increments, 10–18 px corners and light shadows for raised controls. Reserve fully rounded shapes for markers, badges, toggles and filter chips.

Icons use local SVG strokes. Give each icon-only control an accessible name. Decorative icons do not contribute to the control name. Keep touch actions around 44 px where possible. Sheet controls, inline links and dense secondary actions use smaller dimensions. Respect reduced motion in both CSS and the camera.

## Layout

- On desktop, a 64 px header sits above a collapsible 388–440 px sidebar and the map. Search and sort stay visible while the result list scrolls. The list and map use the same selected record.
- At widths up to 820 px or heights up to 540 px, show a floating search form and a four-item bottom bar. Respect safe areas and the visual viewport. Hide redundant map summaries while the mobile sheet supplies the current result.
- The low sheet shows the selected location, price, walk or drive and directions. Swipe sideways to change the selected record. The middle sheet pairs the list and map. The upper sheet dedicates the usable area to scrolling. On short landscape displays at least 700 px wide, the middle position places results beside the route.
- Let vertical content scroll within its own container. Capture a sheet drag only on its handle. Keep the chevrons, tap, arrow keys, Home and End as alternatives. Contact with a list item must never move the pin.
- Filters open in a drawer on desktop and a bottom dialog on phones. Keep Clear all and Apply filters visible. Draft changes take effect on submission. In the results strip a chip removes one condition immediately and Clear all resets the search limits. Ranking preferences remain independent.

## Cards and evidence

Use the server rank and one relevant badge on the card. Retain all awards, detailed charges, sources and applicable terms in Details. Keep taxes, unconfirmed fees, access warnings and event cautions near the estimate. A zero applies only when supported by that stay. Price uncertainty must never be formatted as zero. Distinguish a later start at the same place from a different nearby listing.

The selected result uses a tinted surface, border, dark rank marker and a single filled directions action. Park here opens a separate review step. A bookmark writes to the existing local collection only after confirmation. Materialise long breakdowns and charts when opened. Keep address wrapping and the estimated total visible at narrow widths.

## Map conventions

| Mark | Meaning |
| --- | --- |
| Coral pin | Its tip is the destination |
| Dot and leader | The dot is the stored parking coordinate. The price may be offset to avoid collisions |
| Dark price | Selected result, with rank where space permits |
| Green, amber, red and grey | Relative price bands and unconfirmed prices. Numeric labels, question marks and cards convey the values |
| Dashed emerald line | Estimated street walk |
| Solid blue line | Mapped drive |
| Fine dotted ends | Estimated connections between endpoints and the street graph |
| C | The saved vehicle |

Crowded views may show a dot in place of a secondary price. Make every option reachable in the list. A result count is a count of grouped listings. There is no occupancy signal. Canvas keys support panning, zoom, fitting the results and centring the pin. Avoid changing a manual camera position on a routine filter update.

## Themes, privacy and failure states

Read the stored light, dark or system choice before painting. Keep local storage keys compatible. Saved places, timers and reports stay in this browser. Request a current position only through the location controls. Explain external handoffs and keep private fields out of shared searches.

Use status text while loading, a specific corrective action for empty results, and retry for transport errors. Discard late replies after a newer query. Use native modal dialogs, labelled inputs and keyboard access. Recheck both themes, accessible names, the list and the map after a control changes. [TESTING.md](TESTING.md) documents the browser checks and device limitations.
