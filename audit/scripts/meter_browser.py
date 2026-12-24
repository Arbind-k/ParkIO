"""Exercise the delayed arrival, short meter and lot cards on the local HTTP app."""

import json
import os
import sys
import threading
from pathlib import Path

from playwright.sync_api import sync_playwright

sys.path.insert(0, str(Path.cwd()))
from backend.search import Engine
from backend.server import make_server


def run(out, pictures=None):
    out.mkdir(parents=True, exist_ok=True)
    checks, errors = {}, []
    with make_server(Engine(), port=0) as app, sync_playwright() as pl:
        thread = threading.Thread(target=app.serve_forever, daemon=True)
        thread.start()
        browser = pl.chromium.launch(
            executable_path=os.environ.get("CHROMIUM"), args=["--disable-gpu"]
        )
        try:
            for name, w, h in (("desktop", 1360, 910), ("phone", 390, 844)):
                pg = browser.new_page(
                    viewport=dict(width=w, height=h), timezone_id="America/Toronto"
                )
                pg.on("pageerror", lambda err: errors.append(str(err)))
                pg.set_default_timeout(8000)
                pg.goto(f"http://127.0.0.1:{app.server_port}/")
                pg.wait_for_function("() => !!data && !!paths")

                def check(key, condition, name=name, pg=pg):
                    checks[name + "_" + key] = bool(
                        pg.evaluate("() => (" + condition + ")")
                    )

                def when(clock, pg=pg):
                    pg.wait_for_function(
                        "() => data?.arrival === '2026-12-22T"
                        + clock
                        + "' && !!selected()"
                    )

                def arrive(clock, pg=pg, when=when):
                    pg.locator("#arrival").fill("2026-12-22T" + clock)
                    pg.locator("#arrival").dispatch_event("change")
                    when(clock)

                def picture(stage, pg=pg, name=name):
                    if pictures:
                        pictures.mkdir(parents=True, exist_ok=True)
                        pg.screenshot(
                            path=str(pictures / (name + "_" + stage + ".png"))
                        )

                # Same resolved pin as the Taylor Street block, without depending
                # on whether a particular suggestion is the first address match.
                pg.evaluate("""() => {
                  address.value = ""; chosenLabel = "";
                  where = { latitude:49.2797802, longitude:-123.1060926 };
                  $('arrival').value = "2026-12-22T21:58"; $('event').checked=true;
                  $('radius').value="1 km"; $('sort').value="nearest"; return search();
                }""")
                when("21:58")
                check(
                    "action",
                    "$('timing').innerText.includes('Arrive 2 min later') && $('timing').innerText.includes('Taylor St') && $('timing').innerText.includes('10:00 PM to midnight') && !$('timing').hidden",
                )
                check(
                    "separate_now",
                    "data.counts.check_price>0 && !data.counts.no_meter_fee && data.paid.every(x=>x.kind!=='street_meter') && !document.body.innerText.includes('$0.05')",
                )
                picture("offer")
                pg.click('[data-group="check_price"]')
                check(
                    "zone",
                    "selected().payment_zone==='67231' && selected().estimated_total_cad===null && !!selected().road_path.length && document.querySelector('.active .price').innerText==='Check price'",
                )
                check(
                    "details",
                    "cards.innerText.includes('2 min in paid hours') && cards.innerText.includes('21:58–22:00') && !cards.innerText.includes('$0.05')",
                )
                check(
                    "no_overflow",
                    "document.documentElement.scrollWidth<=innerWidth+1 && $('tabs').scrollWidth<=$('tabs').clientWidth+1 && cards.scrollWidth<=cards.clientWidth+1",
                )
                picture("review")
                count = pg.evaluate("data.free_later.count")
                pg.click("#timing button")
                when("22:00")
                check(
                    "waiver",
                    f"group==='no_meter_fee' && selected().estimated_total_cad===0 && selected().payment_zone==='67231' && data.counts.no_meter_fee==={count} && !data.free_later",
                )
                check(
                    "preserved",
                    "data.departure==='2026-12-23T00:00' && data.radius_km===1 && data.duration_minutes===120 && data.event==='event' && data.sort==='nearest' && data.origin.latitude===49.2797802 && data.origin.longitude===-123.1060926",
                )
                picture("applied")
                pg.click("#timing button")
                when("21:58")
                check(
                    "undo",
                    "data.departure==='2026-12-22T23:58' && data.free_later.wait_minutes===2",
                )
                arrive("21:30")
                check(
                    "thirty",
                    "data.free_later.wait_minutes===30 && $('timing').innerText.includes('30 min later')",
                )
                arrive("21:29")
                check("cutoff", "!data.free_later && $('timing').hidden")
                arrive("21:59")
                check(
                    "last_minute",
                    "$('timing').innerText.includes('1 min later') && data.free_later.wait_minutes===1",
                )
                pg.select_option("#duration", "720")
                pg.wait_for_function("() => data?.duration_minutes===720")
                check("no_partial_waiver", "!data.free_later && $('timing').hidden")
                pg.select_option("#duration", "120")
                pg.wait_for_function("() => data?.duration_minutes===120")
                pg.fill("#address", "1221 Thurlow Street")
                check("stale", "!data && $('timing').hidden && !cards.children.length")
                pg.evaluate("""() => {
                  $('duration').value='30'; $('arrival').value='2026-12-22T10:00';
                  $('event').checked=false; $('go').click();
                }""")
                when("10:00")
                check(
                    "unit",
                    "data.paid.some(r=>r.location_id==='precise-1221-thurlow-street' && r.estimated_total_cad===3) && cards.innerText.includes('30 min stay · 1 hour billed')",
                )
                picture("thurlow")
                pg.fill("#address", "657 Hornby Street")
                pg.select_option("#duration", "60")
                pg.wait_for_function(
                    "() => data?.duration_minutes === 60 && data?.counts.check_price > 0"
                )
                pg.click('[data-group="check_price"]')
                check(
                    "conflicting_lot",
                    "data.check_price.some(x=>x.location_id==='a9113' && x.approach_street==='Hornby Street') && cards.innerText.includes('Conflicting published rates') && !cards.innerText.includes('$5.01')",
                )
                pg.close()
        finally:
            browser.close()
            app.shutdown()
            thread.join()
            result = dict(browser=browser.version, checks=checks, errors=errors)
            (out / "meter_browser.json").write_text(json.dumps(result, indent=2) + "\n")
            print(json.dumps(result, indent=2))
    if errors or not all(checks.values()) or len(checks) != 30:
        raise SystemExit("See meter_browser.json")


if __name__ == "__main__":
    run(Path(sys.argv[1]), Path(sys.argv[2]) if len(sys.argv) > 2 else None)
