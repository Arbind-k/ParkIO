# ParkIO · Downtown Vancouver

**Local parking planner for supervised testing.** Compare full-stay CAD estimates, street-based walks and mapped drives. The planner runs on your computer. The export is dated December 21, 2026. A result does not establish vacancy, legal permission, entrance access or the final bill.

[UI redesign report](UI_REDESIGN_REPORT.md) · [Design system](UI_DESIGN_SYSTEM.md) · [Test results](TESTING.md) · [Privacy](PRIVACY.md)

Search a destination and set a Vancouver arrival and duration. The highlighted card shows your estimated total, walk and any rate warning. **Get directions** opens the route choices. The number of results counts grouped listings. All availability is unknown.

## Run in VS Code on macOS

1. In Finder, double-click the ZIP. Open the extracted **ParkIO** folder in VS Code with **File → Open Folder**. The top level contains `backend`, `ParkIO_Cleaned_Data`, `data` and `audit`.
2. Choose **Terminal → New Terminal**. Use a current Python 3 with the Vancouver time zone database. Python 3.12 was used for the audit. If Python is missing, install it from [python.org](https://www.python.org/downloads/macos/) and restart the terminal.
3. Select **Terminal → Run Task → ParkIO – Start local server**. You can also start it from the terminal with the following commands.

```sh
python3 --version
python3 -c "from zoneinfo import ZoneInfo; print(ZoneInfo('America/Vancouver'))"
python3 -m backend
```

4. Open [the local map](http://127.0.0.1:8000/). Keep the terminal open. Press **Control+C** to stop. The application and unit tests use the Python standard library. The included map, search and pricing work offline. Following a source or external map link leaves the local app.

## A three-minute walkthrough

1. Search for **Rogers Arena**. Set **December 28, 2026 at 10 AM**, **2 hours**, **1.5 km**, **Best Value**, with no filters or event override. With balanced preferences and no driving origin, the first stop is **605 Expo Blvd** at **$2.00**. The closest comparable stop is **$5.00**. Compare the three-minute and one-minute walk estimates. Open **Details** to see charges and terms.
2. Open **Filters** and choose **Under $5**. Choose **Apply filters**. Remove the budget pill. Try a walk limit or vehicle height. Use **Show more** to append results. Open **Price map** to compare prices or **More → Price map by area** for area summaries.
3. Search **BC Place** and turn on **Event parking** in Filters. Compare the new access and price warnings. Clear the override. Use **More → Compare arrival times** to apply another start. Try **550 Taylor Street** at **9:58 PM** for two hours. Compare the estimate with a **10 PM** arrival. A later start is valid only if you actually arrive then.
4. Select a card or marker and choose **Get directions** to see the drive, return walk or external directions. **Park here** checks the current rate and lets you save a level, stall or note. End or discard a session under **My Parking**. Keep the page open for reminders. **Saved** manages parking, favourites and recent searches. **More** includes appearance settings, sharing, private reports, sign checks and data deletion.

## Read the map

- Tap the map, drag the coral pin, use the location arrow or select an address suggestion. Tap the arrival or duration to edit it. The radius is under **Filters → Distance**. On a phone, drag the handle or tap its chevrons for a summary, a half sheet or the full list. Swipe the collapsed summary sideways to compare. Lower the sheet to reveal the zoom buttons. The bottom bar opens Explore, Saved, My Parking and More.
- Best Value, Closest and Cheapest use a straight-line radius around the destination. Shortest walk uses the estimated walk. **Shortest drive** measures the road route from the destination, excluding dotted gaps. The separate driver setting in Filters can inform Best Value and Directions. Routes cannot verify sidewalk access, garage doors or temporary closures.
- The legacy example still works. At Rogers Arena on December 22, 2026 at 10 AM for two hours, Impark 1888 has a regular $2 estimate and a roughly 92 m mapped drive from the pin. The starting and ending gaps are about 56 m and 13 m. Review [the original route audit](audit/PRICING_AND_ROUTES.md).
- **Check price** marks uncertain totals, including payments under five minutes or under $1 at a meter. **No meter fee** applies only to the whole requested stay. A 30-minute regular visit at 1221 Thurlow buys a full first hour. Compare actual billed time, taxes, posted signs and access terms before parking.
- The local snapshot accepts whole minutes in 2026–27 for up to 24 hours. The March 2026 clock transition has a conservative exclusion. Use a fixed in-range date for replay. [Business rules](BUSINESS_RULES.md) explain the limits.

## Verify the installation

Open another terminal from the same project root.

```sh
python3 -m unittest discover -s backend/tests -v
python3 -m qa.search_contracts
python3 ParkIO_Cleaned_Data/06_Documentation/validate.py
curl -s http://127.0.0.1:8000/api/health | python3 -m json.tool
curl -s http://127.0.0.1:8000/api/search \
  -H 'Content-Type: application/json' \
  -d '{"address":"Rogers Arena","arrival":"2026-12-22T10:00","duration_minutes":120,"limit":1}' \
  | python3 -m json.tool
```

## Reproduce the original engineering audit

These commands are preserved for the supplied version. Its archived browser scripts refer to the previous interface. Use [current verification instructions](TESTING.md) to exercise the new interface. The original audit baseline predates this upgrade.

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

Omit `--browser` and `--benchmark` for the numerical, dataset, unit and HTTP checks alone. Set `CHROMIUM` to an existing compatible Chromium executable if needed. The baseline rebuild uses unchanged inputs plus the original versions of edited files. It runs in a disposable folder and records expected regression failures. Timing, system date and machine details vary. See [historical results](audit/PRICING_AND_ROUTES.md) and the [earlier audit](audit/TEST_RESULTS.md).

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

## Applying changes to an existing checkout

Use the separate `ParkIO-UI-Redesign.patch` only if you are updating a matching checkout of the supplied version. The complete ZIP already contains the changes. See [the handoff instructions](UI_REDESIGN_REPORT.md) before applying the patch.

## Current engineering guide

- [Architecture and rollback](ARCHITECTURE.md), [API](API_DOCUMENTATION.md) and [ranking](RECOMMENDATION_ENGINE.md)
- [Data dictionary](DATA_DICTIONARY.md), [observation pipeline](MACHINE_LEARNING.md) and [privacy](PRIVACY.md)
- [Changes](CHANGELOG.md), [verified status](PROJECT_STATUS.md) and [release priorities](ROADMAP.md)

## Original technical references

- [Audit decision, defects and scores](audit/BACKEND_AUDIT_REPORT.md)
- [Architecture](audit/ARCHITECTURE.md) and [API reference](backend/README.md)
- [Distance tests](audit/GEOSPATIAL_VALIDATION_REPORT.md), [performance](audit/PERFORMANCE_REPORT.md) and [release plan](audit/PRODUCTION_ROADMAP.md)
- [Source data notes](ParkIO_Cleaned_Data/README.md) and [changes](audit/CHANGELOG.md)

Keep the development service on loopback. There is no authentication or live data feed. Code is under the supplied MIT notices. Road data © OpenStreetMap contributors, ODbL 1.0. Contains information licensed under the Open Government Licence – Vancouver. Retain the attribution and review source terms before distribution.
