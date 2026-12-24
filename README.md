# ParkIO · Downtown Vancouver

**Local parking planner for supervised testing.** Compare estimated CAD charges and shortest mapped drives from a pin. The export is dated December 21, 2026. A result does not establish vacancy, legal permission, entrance access or the final bill.

## Run on macOS in VS Code

1. In Finder, double-click the ZIP. Open the extracted **ParkIO** folder in VS Code with **File → Open Folder**. The top level contains `backend`, `ParkIO_Cleaned_Data`, `data` and `audit`.
2. Choose **Terminal → New Terminal**. Use a current Python 3 with the Vancouver time zone database. Python 3.12 was used for the audit. If Python is missing, install it from [python.org](https://www.python.org/downloads/macos/) and restart the terminal.
3. Run these commands in that folder.

```sh
python3 --version
python3 -c "from zoneinfo import ZoneInfo; print(ZoneInfo('America/Vancouver'))"
python3 -m backend
```

4. Open [the local map](http://127.0.0.1:8000/). Keep the terminal open. Press **Control+C** to stop. The application and unit tests use the Python standard library. The included map, search and pricing work offline. Following a source or external map link leaves the local app.

Try **Rogers Arena**, December 22, 2026 at **10:00**, two hours and a 1.5 km drive. The regular estimate for Impark 1888 is $2. The drive is about 92 m. The pin sits about 56 m from the start road, and the parking marker is about 13 m from the route end. The dotted gaps are unverified. Turn on **Event parking** to remove the ordinary quote at affected lots.

## Short stays and later arrivals

Try a two-hour visit at **9:58 PM** near **550 Taylor Street**. In the final 30 minutes before 10 PM, ParkIO checks whether the same stay can fit entirely in the meter-free window at nearby blocks. **Show $0 meters at 10:00 PM** moves both the start and end by two minutes. You can restore the first search with **Back to 9:58 PM**. Only arrive later if possible. If you park while payment applies, pay on arrival. Check signs and local restrictions.

- **Paid** compares estimates using the billing rule at each location. For example, a 30-minute regular stay at 1221 Thurlow buys a full first hour. The card shows both times.
- **Check price** separates uncertain meter minimums and conflicting facility tariffs. ParkIO withholds the total for a meter payment under five minutes or under $1. This is a display rule. The payment channel determines what you can actually buy.
- **$0 meters** requires a full visit without a standard meter charge. Each result is a location reference and gives no guarantee of a vacant space.
- [Pricing and route review](audit/PRICING_AND_ROUTES.md) covers the new checks, sources, updated entrance references and remaining limits.

## Read the map

- Tap a blank area to place a starting pin, drag the coral marker to reposition it or type an address and choose a suggestion. When points disagree, confirm the location on the map.
- **Max drive** filters the blue road path only. The app follows mapped car roads from a point near the pin toward a point near parking. The pin can be a destination you intend to visit, but this measurement still starts there. It does not measure the walk back. The detail panel shows straight-line separation separately.
- Estimates use the requested whole stay. The source may omit fees, taxes, gate changes, event rules, operator holiday exceptions and access restrictions. Compare signage before parking. The zero-meter group still requires legal curb access. Offers require eligibility. Tips are unverified.
- The local snapshot accepts whole minutes in 2026–27. The clock change on March 8, 2026 has a conservative exclusion. Dates outside the snapshot require new validated data. Use a fixed in-range date when replaying the audit.

## Verify the installation

Open another terminal from the same project root.

```sh
python3 -m unittest discover -s backend/tests -v
python3 ParkIO_Cleaned_Data/06_Documentation/validate.py
curl -s http://127.0.0.1:8000/api/health | python3 -m json.tool
curl -s http://127.0.0.1:8000/api/search \
  -H 'Content-Type: application/json' \
  -d '{"address":"Rogers Arena","arrival":"2026-12-22T10:00","duration_minutes":120,"limit":1}' \
  | python3 -m json.tool
```

## Reproduce the engineering audit

For the optional audit tools, use Python 3.12 and a separate virtual environment. Select that interpreter in VS Code with **Command+Shift+P → Python: Select Interpreter**. Package and browser installation require Internet access. All application testing runs on loopback. Stop any manual server first or use `PARKIO_TEST_PORT=0` as shown below. The runner writes into a **new** results directory. Pick a new name for each repetition.

```sh
python3 -m venv .venv
source .venv/bin/activate
python3 -m pip install -r audit/requirements.txt
python3 -m playwright install chromium
PARKIO_TEST_PORT=0 python3 audit/scripts/run.py ../parkio-after --browser --benchmark
PARKIO_TEST_PORT=0 python3 audit/scripts/run.py ../parkio-before --before --browser --benchmark
python3 audit/scripts/short_stays.py ../parkio-short
python3 audit/scripts/meter_browser.py ../parkio-ui
python3 audit/scripts/approaches.py ../parkio-addresses
python3 audit/scripts/all_routes.py ../parkio-routes
```

Omit `--browser` and `--benchmark` for the numerical, dataset, unit and HTTP checks alone. Set `CHROMIUM` to an existing compatible Chromium executable if needed. The baseline rebuild uses unchanged inputs plus the original versions of edited files. It runs in a disposable folder and records expected regression failures. Timing, system date and machine details vary. See [current results](audit/PRICING_AND_ROUTES.md) and the [earlier audit](audit/TEST_RESULTS.md).

## Troubleshooting

| Symptom | Action |
| --- | --- |
| Python cannot find backend | Use `pwd` and `ls`. Open the folder containing `backend` in VS Code and run the module from its parent. |
| Address already in use | Run `python3 -m backend --port 8080` and open [port 8080](http://127.0.0.1:8080/). |
| Missing time zone | Update macOS or install `tzdata` with `python3 -m pip install tzdata` in a virtual environment. |
| Missing export, columns or inconsistent keys | Re-extract the complete bundle. For a validated alternate copy pass `--data-root "/full/path/to/ParkIO_Cleaned_Data"`. The graph, curated gates and snapshot years are version-specific. |
| Empty results or an imprecise pin | Confirm the arrival and stay, move nearer the intended street, or expand the drive radius. A 422 response requires a different pin. A 409 response requires a choice. |
| Blank map or old interface | Visit the loopback URL served by Python, then hard-refresh. The HTML file in the legacy data folder is a separate historic guide. |
| Browser test download fails | Use the numerical suite alone or point `CHROMIUM` to a compatible installed executable. Application startup requires no browser downloads. |

## Technical references

- [Audit decision, defects and scores](audit/BACKEND_AUDIT_REPORT.md)
- [Architecture](audit/ARCHITECTURE.md) and [API reference](backend/README.md)
- [Distance tests](audit/GEOSPATIAL_VALIDATION_REPORT.md), [performance](audit/PERFORMANCE_REPORT.md) and [release plan](audit/PRODUCTION_ROADMAP.md)
- [Source data notes](ParkIO_Cleaned_Data/README.md) and [changes](audit/CHANGELOG.md)

Keep the development service on loopback. There is no authentication or live data feed. Code is under the supplied MIT notices. Road data © OpenStreetMap contributors, ODbL 1.0. Contains information licensed under the Open Government Licence – Vancouver. Retain the attribution and review source terms before distribution.
