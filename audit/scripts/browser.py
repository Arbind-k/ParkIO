"""Playwright exercises actual static files and the loopback HTTP server, including delayed replies."""

import json
import os
import sys
import threading
from pathlib import Path

from playwright.sync_api import sync_playwright

sys.path.insert(0, str(Path.cwd()))
from backend.search import Engine
from backend.server import make_server

INSTRUMENT = """
  const nativeFetch=window.fetch.bind(window);
  window.payloads=[];window.held=false;window.holdNext=false;
  window.fetch=async function(path,opts) {
    if(path!=='/api/search')return nativeFetch(path,opts);
    payloads.push(JSON.parse(opts.body));
    const hold=holdNext;
    holdNext=false;
    const result=await nativeFetch(path,opts);
    if(hold)await new Promise(resolve=>{window.release=resolve;held=true});
    return result;
  };
  const pen=CanvasRenderingContext2D.prototype;
  for (const method of ['beginPath','moveTo','lineTo','stroke']) {
    const original=pen[method];
    pen[method]=function(...args){
      if(method==='beginPath')this.currentLine=[];
      if(method==='moveTo'||method==='lineTo')this.currentLine?.push(args);
      if(method==='stroke'&&this.strokeStyle==='#126cce')window.blue=this.currentLine;
      return original.apply(this,args);
    }
  }
"""


def run(out):
    with make_server(Engine(), port=0) as app:
        thread = threading.Thread(target=app.serve_forever, daemon=True)
        thread.start()
        checks = {}
        errors = []
        try:
            with sync_playwright() as pl:
                b = pl.chromium.launch(
                    executable_path=os.environ.get("CHROMIUM"), args=["--disable-gpu"]
                )
                version = b.version
                page = b.new_page(
                    viewport={"width": 1410, "height": 940}, device_scale_factor=2
                )
                page.set_default_timeout(10000)
                page.on("pageerror", lambda err: errors.append(str(err)))
                page.add_init_script(INSTRUMENT)
                ev = page.evaluate

                def wait(expression):
                    for _ in range(160):
                        if ev("() => (" + expression + ")"):
                            return
                        page.wait_for_timeout(50)
                    raise TimeoutError(expression)

                try:
                    page.goto("http://127.0.0.1:" + str(app.server_port) + "/")
                    wait('typeof paths!=="undefined" && !!paths')
                    ev(
                        """() => {address.value="Rogers Arena";$('arrival').value='2026-12-22T10:00';$('go').click()}"""
                    )
                    wait('data?.arrival==="2026-12-22T10:00" && markers.length>1')
                    checks["first_tariff"] = ev(
                        'selected().location_id==="i1888" && document.querySelector(".active .price").textContent==="$2.00"'
                    )
                    checks["endpoint_disclosure"] = ev(
                        "document.querySelector('.extra').textContent.includes('56 m at the pin') && document.querySelector('.extra').textContent.includes('13 m at parking')"
                    )
                    checks["roundtrip"] = ev(
                        """[[49.28,-123.12],[49.3,-123.14],[49.276,-123.11]].every(([y,x])=>{const q=ll(...world(screen(xy(y,x))));return Math.abs(q.latitude-y)<1e-10 && Math.abs(q.longitude-x)<1e-10})"""
                    )
                    checks["markers"] = ev(
                        "markers.every(m=>gap(m.pt,screen(xy(options()[m.i].latitude,options()[m.i].longitude)))<.001)"
                    )
                    checks["polyline"] = ev(
                        "blue.length===selected().road_path.length && blue.every((p,i)=>gap(p,screen(xy(...selected().road_path[i])))<.01)"
                    )
                    box = page.locator("#map").bounding_box()

                    def mouse(p):
                        return box["x"] + p[0], box["y"] + p[1]

                    mark = ev("markers.find(m=>m.i===1).label")
                    page.mouse.click(*mouse(mark))
                    checks["marker_to_card"] = ev(
                        'active===1 && cards.children[1].classList.contains("active") && $("route").textContent.includes(km(selected()))'
                    )
                    page.locator("#cards .select").nth(2).click()
                    checks["card_to_path"] = ev(
                        'active===2 && blue.length===selected().road_path.length && $("route").textContent.includes(short(selected()))'
                    )
                    page.select_option("#duration", "60")
                    wait("data?.duration_minutes===60")
                    page.select_option("#radius", "1 km")
                    wait("data?.radius_km===1")
                    page.select_option("#sort", "nearest")
                    wait("data?.sort==='nearest'")
                    page.check("#event")
                    wait("data?.event==='event'")
                    checks["filters"] = ev(
                        'payloads.at(-1).duration_minutes===60 && data.radius_km===1 && data.event_rates.length>0 && data.sort==="nearest"'
                    )
                    page.uncheck("#event")
                    wait("data?.event==='unknown'")
                    # Pick a point without a marker or floating control.
                    pt = ev(
                        """() => {for(let x=W*.25;x<W*.75;x+=30)for(let y=H*.3;y<H*.7;y+=28)if(gap([x,y],screen(pin))>80 && !markers.some(m=>gap(m.label,[x,y])<28))return [Math.round(x),Math.round(y)]}"""
                    )
                    expected = ev("p=>ll(...world(p))", pt)
                    page.mouse.click(*mouse(pt))
                    wait('data?.origin.source==="pin"')
                    sent = ev("payloads.at(-1)")
                    checks["canvas_click"] = all(
                        abs(expected[k] - sent[k]) < 1e-7 for k in expected
                    )
                    p = ev("screen(pin)")
                    scale = ev("scale")
                    page.mouse.move(*mouse((p[0], p[1] - 17)))
                    page.mouse.down()
                    page.mouse.move(*mouse((p[0] + 41, p[1] + 5)), steps=6)
                    page.mouse.up()
                    wait(
                        "!!data && Math.abs(data.origin.latitude-"
                        + str(sent["latitude"])
                        + ")>.000001"
                    )
                    new = ev("payloads.at(-1)")
                    checks["drag"] = (
                        abs(new["latitude"] - sent["latitude"] + 22 / scale / 111220)
                        < 1e-7
                        and abs(
                            new["longitude"] - sent["longitude"] - 41 / scale / 72740
                        )
                        < 1e-7
                    )
                    page.fill("#address", "605 Expo")
                    wait("suggestions.childElementCount>0 && !suggestions.hidden")
                    page.locator("#suggestions button").first.click()
                    wait('data?.origin.label.includes("605 Expo")')
                    checks["suggestion"] = ev(
                        'address.value.includes("605 Expo") && Math.abs(data.origin.latitude-49.2785357)<.00001'
                    )
                    ev("holdNext=true")
                    page.select_option("#duration", "90")
                    wait("held")
                    page.fill("#address", "Gastown")
                    ev("release()")
                    page.wait_for_timeout(250)
                    checks["edit_invalidates_pending"] = ev(
                        "data===null && cards.childElementCount===0"
                    )
                    page.click("#go")
                    wait("data?.origin.label==='Gastown'")
                    ev("held=false;holdNext=true")
                    page.mouse.click(*mouse(ev("[W*.38,H*.41]")))
                    wait("held")
                    page.mouse.click(*mouse(ev("[W*.58,H*.48]")))
                    wait("data?.origin.source==='pin'")
                    ev("release()")
                    page.wait_for_timeout(300)
                    checks["latest_pin_wins"] = ev(
                        "data.origin.latitude===payloads.at(-1).latitude && data.origin.longitude===payloads.at(-1).longitude"
                    )
                    page.fill("#address", "Science World")
                    page.click("#go")
                    wait(
                        '!suggestions.hidden && statusLine.classList.contains("error")'
                    )
                    checks["ambiguous"] = ev(
                        "suggestions.childElementCount>=2 && !data"
                    )
                    page.locator("#suggestions button").last.click()
                    wait("data?.origin.source==='pin'")
                    checks["exact_choice"] = ev(
                        "Math.abs(data.origin.longitude+123.102254)<1e-7"
                    )
                    page.set_viewport_size({"width": 390, "height": 844})
                    wait("W<400")
                    checks["mobile_width"] = ev(
                        "document.documentElement.scrollWidth<=innerWidth+1 && gap(world(screen(pin)),pin)<1e-7"
                    )
                    checks["no_js_errors"] = not errors
                except Exception as ex:
                    errors.append(str(ex)[:380])
                finally:
                    status = {
                        "chromium": version,
                        "checks": checks,
                        "errors": errors,
                        "payloads": ev("payloads"),
                    }
                    (out / "browser.json").write_text(json.dumps(status, indent=2))
                    print(checks, errors)
                    b.close()
        finally:
            app.shutdown()
            thread.join(5)
    if errors or not all(checks.values()):
        sys.exit(1)


if __name__ == "__main__":
    run(Path(sys.argv[1]))
