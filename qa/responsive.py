"""Check the redesigned UI at each target viewport in light and dark themes."""
import json
import sys
from pathlib import Path

from webkit import Web, wait

sizes = [(320,568), (375,667), (390,844), (430,932), (844,390), (768,1024),
         (1024,1366), (1280,720), (1440,900), (1920,1080), (2560,1440)]
out = Path(sys.argv[1])
out.mkdir(parents=True, exist_ok=True)
p = Web()
issues = []
results = []

def run(s):
    return p.js("(()=>{" + s + ";return true})()")

def settle():
    wait(.15)
    p.until("!document.getAnimations().some(a=>a.playState==='running') && !motion && !scheduled")

def verify(label, s):
    errors = p.js("""(()=>{
    const errors=[], rect=e=>e.getBoundingClientRect(), bounds=e=>{
      const r=rect(e);
      return r.width>0 && r.height>0 && r.left>=-1 && r.right<=innerWidth+1 && r.top>=-1 && r.bottom<=innerHeight+1;
    };
    const hit=e=>{const r=rect(e);return e.contains(document.elementFromPoint(r.left+r.width/2,r.top+r.height/2));};
    const test=(name,ok)=>{if(!ok) errors.push(name)};
    const noScroll=e=>e.scrollWidth<=e.clientWidth+1;
    const separate=(a,b)=>{const x=rect(a),y=rect(b);return x.right<=y.left+1||y.right<=x.left+1||x.bottom<=y.top+1||y.bottom<=x.top+1};
    """+s+""";return errors})()""")
    results.append([key,label,errors])
    if errors:
        print("FAIL",key,label,errors,flush=True)
        issues.append((key,label,errors))
        p.shot(out/(key+"-"+label+".png"))

p.goto()
p.until("typeof data!=='undefined' && data && !$('go').disabled")
run('address.value="Rogers Arena";$("arrival").value="2026-12-28T10:00";$("duration").value="120";$("filters").requestSubmit()')
p.until('data?.arrival==="2026-12-28T10:00" && !$("go").disabled')
for w,h in sizes:
    p.size(w,h)
    for theme in ("light","dark"):
        key = f"{w}x{h}-{theme}"
        run(f'$("theme").value="{theme}";$("theme").onchange();sheet(1);list.scrollTop=0')
        settle()
        verify("results", """
          test("theme",document.documentElement.dataset.theme===$("theme").value);
          test("page width",noScroll(document.documentElement)&&noScroll(document.body));
          test("content width",noScroll(list)&&noScroll($("filter-strip"))&&noScroll($("filters"))&&noScroll(document.querySelector("header")));
          test("price",Array.from(cards.querySelectorAll(".price")).every(e=>noScroll(e)&&e.textContent.length>0));
          for(const id of ["go","open-time","duration","more","saved","session","tools","sort","address","recenter","heat","focus","locate"]){
            const el=$(id);
            test(id,bounds(el)&&hit(el));
          }
          test("canvas",bounds(canvas)&&Math.abs(canvas.clientWidth-W)<2&&Math.abs(canvas.clientHeight-H)<2);
          const b=rect(canvas), [x,y]=screen(pin);
          test("pin",document.elementFromPoint(b.left+x,b.top+y-13)===canvas);
          test("selected marker",markers.some(m=>m.i===active&&!m.dot&&document.elementFromPoint(b.left+m.label[0],b.top+m.label[1])===canvas));
          test("list",list.clientHeight>=64&&list.scrollHeight>list.clientHeight);
          test("bottom",bounds($("results"))&&separate($("results"),document.querySelector("header")));
          test("sort",separate($("stats"),$("sort")) && separate($("sort"),$("more")));
          list.scrollTop=list.scrollHeight;
          test("paging",bounds($("pager").querySelector("button"))&&hit($("pager").querySelector("button")));
          list.scrollTop=0;
        """)
        p.shot(out/(key+".png"))
        run('$("heat").click()')
        settle()
        if w<=375 and theme=="light":
            p.shot(out/(key+"-price.png"))
        verify("layer",'''const [x,y]=screen(pin), b=rect(canvas);
          test("pin",document.elementFromPoint(b.left+x,b.top+y-19)===canvas);
          test("key",noScroll($("legend"))&&bounds($("legend"))&&separate($("legend"),document.querySelector(".zoom"))&&separate($("legend"),$("results")));''')
        run('$("heat").click()')
        settle()
        run('$("more").click()')
        settle()
        verify("filters", """
          const dialog=$("advanced"), apply=dialog.querySelector(".primary");
          test("open",dialog.open&&dialog.contains(document.activeElement)&&bounds(dialog));
          test("width",noScroll(dialog));
          test("apply",bounds(apply)&&hit(apply));
          dialog.scrollTop=dialog.scrollHeight;
          test("footer",hit(apply)&&hit($("reset")));
        """)
        run('$("advanced").close();$("open-time").click()')
        settle()
        verify("time", '''test("time dialog",noScroll($("time-dialog"))&&bounds($("time-dialog"))&&hit($("time-apply")));''')
        run('$("time-cancel").click()')
        if p.js("mobile()"):
            # A new headless X11 window first needs an actual pointer press to
            # receive native focus events. A JavaScript focus() alone may not do so.
            point=p.js("(()=>{const r=address.getBoundingClientRect();return [r.left+32, r.top+r.height/2]})()")
            p.pointer(*point)
            settle()
            verify("suggestions", 'test("suggestions",bounds(suggestions)&&noScroll(suggestions)&&hit(suggestions.querySelector("button")))')
            run("closeSuggestions();address.blur();sheet(0)")
            settle()
            verify("peek", """
              test("collapsed",sheetLevel()===0 && bounds($("peek")) && noScroll($("peek"))&&hit($("peek").querySelector(".primary")));
              test("map buttons",["focus","minus","plus"].every(id=>bounds($(id))&&hit($(id))));
            """)
            run('$("handle").dispatchEvent(new KeyboardEvent("keydown",{key:"End"}))')
            settle()
            verify("full", """
              test("expanded",sheetLevel()===2 && separate($("filters"),$("results"))&&hit($("more")));
              test("list",noScroll(list)&&list.clientHeight>100);
            """)
            run('$("down").click()')
        print("Checked",key,flush=True)
p.close()
(out/"checks.json").write_text(json.dumps(results,indent=2)+"\n")
print(len(results),"groups,",len(issues),"failures",flush=True)
assert not issues, issues
