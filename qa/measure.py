"""Repeatable local benchmark. Supply URL, output directory and view."""
import json, sys, time, statistics, math, urllib.request
from pathlib import Path
url, path, view=sys.argv[1:]
out=Path(path)
out.mkdir(exist_ok=True,parents=True)
summary={}
def summarize(name,t):
    summary[name]={'n':len(t),'median_ms':round(statistics.median(t),2),'p95_ms':round(sorted(t)[math.ceil(.95*len(t))-1],2)}
def post(q):
    start=time.perf_counter()
    with urllib.request.urlopen(urllib.request.Request(url+'/api/search',data=json.dumps(q).encode(),headers={'Content-Type':'application/json'})) as res:
        j=json.load(res)
    return j,1000*(time.perf_counter()-start)
base=dict(address='Rogers Arena',arrival='2026-12-28T10:00',duration_minutes=120,view=view,radius_km=1.5)
for i,changes in enumerate([{},dict(address='BC Place',event='event'),dict(address='550 Taylor Street',arrival='2026-12-28T21:58',sort='cheapest'),dict(address='Canada Place',sort='walk'),dict(arrival='2026-12-28T22:00'),dict(sort='drive')]):
    query=base|changes
    res,elapsed=post(query)
    (out/f'case{i}.json').write_text(json.dumps(dict(request=query,response=res),indent=2))
    print(i,len(res['options']),[(r['location_id'],r['estimated_total_cad']) for r in res['options'][:5]])
summarize('repeat_http',[post(base)[1] for _ in range(24)])
summarize('varied_http',[post(base|dict(arrival=f'2027-01-{1+i:02}T{9+i%10:02}:17',address=['Rogers Arena','Canada Place','BC Place'][i%3]))[1] for i in range(21)])
from webkit import Web,wait
page=Web()
ts=[]
for i in range(10):
    page.goto(url)
    page.until('document.querySelector("#cards article") !== null')
    ts.append(page.js('performance.now()'))
summarize('initial_cards',ts)
page.js("($('arrival').value='2026-12-28T10:00',$('arrival').dispatchEvent(new Event('change')))")
page.until('data?.arrival==="2026-12-28T10:00"')
for w,h in [(1440,900),(390,844),(320,670)]:
    page.size(w,h)
    page.shot(out/f'layout-{w}.png')
if view == "planner":
    page.size(1440,900)
    for name, action in [
        ("filter", """$('more').click();Array.from($('price-presets').children).find(e=>e.textContent==='Under $10').click();$('custom').requestSubmit()"""),
        ("sort", """$('sort').value=data.sort==='value'?'nearest':'value';$('sort').dispatchEvent(new Event('change'))"""),
        ("selection", "selectRow((active+1)%options().length,false,true)"),
    ]:
        samples=[]
        for _ in range(20):
            page.js("(()=>{window.elapsed=null;const start=performance.now();"+action+
                    ";function end(){if ($('go').disabled) requestAnimationFrame(end);else window.elapsed=performance.now()-start}requestAnimationFrame(end);return true})()")
            page.until("elapsed!==null")
            samples.append(page.js("elapsed"))
        summarize(name,samples)
print('browser',page.js('navigator.userAgent'))
page.close()
print(summary)
(out/'measure.json').write_text(json.dumps(summary,indent=2)+'\n')
