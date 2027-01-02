# ParkIO

Compare estimated parking costs and walking times in downtown Vancouver. Start with an address, landmark or dropped pin. Choose your arrival time and length of stay, then compare the route and price for each option.

The bundled data covers parking periods in **2026 and 2027**. Prices are estimates in Canadian dollars. Check posted rates, gate hours and restrictions when you arrive. ParkIO has no live vacancy feed. Conditional offers require eligibility, and community reports remain unverified.

## Run locally

1. Extract the entire ZIP. Open the folder containing `backend/`, `data/` and this README in VS Code.
2. Use Python 3.10 or newer with Vancouver time zone data. Open **Terminal → New Terminal** and run

   ```bash
   python3 -m backend
   ```

3. Open [ParkIO](http://127.0.0.1:8000) in a modern browser. Press **Ctrl+C** in the terminal to stop. Restart after changing source files or data because the server loads them at startup.

The app uses Python's standard library and native browser modules. No frontend build or package install is required on systems with time zone data. If Python reports a missing Vancouver time zone, install the fallback with `python3 -m pip install tzdata`.

### Launch options

| Option | Purpose |
| --- | --- |
| `--port 0` | Choose a free port and print its URL. The default is 8000. |
| `--host 127.0.0.1` | Keep the default local binding. |
| `--data-root data` | Read the bundled flat CSVs. A legacy export root containing `01_Cleaned_Data`, `05_Manual_Review` and `07_Historical_Data` also works. |
| `--events events.json` | Load a local JSON array of sourced venue events. Each entry needs a venue, name, start, updated time and HTTPS source. Explicit closures or event prices also require a confirmed end. See `backend/events.py`. |
| `--sign-ocr` | Enable optional local sign recognition with Tesseract and English language data. Only localhost and 127.0.0.1 are supported for OCR. Typed sign checks work without it. |

Saved places, sessions, reports and preferences use the browser's storage for the current origin. Use the same host and port to find them again.

## Verify changes

Run these commands from the project root. The Python tests use the included data and start temporary HTTP servers on loopback.

```bash
python3 -m unittest discover -s tests -v
```

- `tests/test_snapshot.py` pins the three Rogers Arena responses. `tests/test_search.py` checks routing, eligibility, paging, event overrides, the two export layouts and response isolation.
- `tests/test_rules.py` covers individual pricing, ranking, geography and clock rules, with small synthetic fixtures.
- `tests/test_http.py` checks HTTP contracts, privacy headers, request limits, module imports and concurrent searches.

### Compare with the original

Extract the unmodified upload separately. Pass the directory containing its `backend/` and `data/` as the first argument. Adjust the example path to match your extraction.

```bash
python3 -B tests/compare.py ../original/ParkIO-main
```

The runner starts two isolated Python processes using the same interpreter, Vancouver clock and requests. It compares serialized metadata, map geometry, search results and errors, ignoring only the top-level `calculation_ms`. It reports each failing request and its first different field, then exits nonzero on a mismatch. Timings cover engine construction and the median of seven warm searches. Large responses never enter the project.

### Check the browser

```bash
python3 -B tests/browser.py
```

Open the printed URL in a fresh private window. The test page creates sample saved data, reloads once and displays the results. Repeat in a fresh private session at a phone-sized viewport, set before loading. To reproduce the desktop and narrow layouts use 1280 × 860 and 390 × 844. Close the private windows and stop the test server with **Ctrl+C**. The normal app never serves the test script.

Also exercise the map with a pointer on the normal app. Select a marker and check the matching card, drag the canvas, zoom, then drop a pin on a mapped street. For a failed pin check, block the next search request in developer tools and click a blank part of the map. The current destination and cards should stay in place. Unblock requests before continuing.

See [Architecture](ARCHITECTURE.md) for a complete request trace and the steps to change a rule.

## Credits

The project [license](LICENSE) is included. Map data © OpenStreetMap contributors (ODbL 1.0). Contains information licensed under the Open Government Licence – Vancouver. Rate and report records retain their individual source links.
