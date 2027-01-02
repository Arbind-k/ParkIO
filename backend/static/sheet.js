import { money, routeDistance, shortAddress } from "./format.js";
import { preserveCamera } from "./map.js";
import { options, selected, selection, trip } from "./state.js";
import { $, action, cards, list, make, mobile, notes, results, withIcon } from "./ui.js";

let selectRow, directions, setPanel;

// The results scroller owns vertical swipes. The handle captures its own pointer
// so a drag across the map never turns into a pin drop or a map pan.
const sheetLevel=()=>Number(document.body.dataset.sheet);
function sheet(position) {
  const level=Math.max(0,Math.min(2,position));
  document.body.dataset.sheet=level;
  $("down").disabled=level===0;
  $("up").disabled=level===2;
  $("handle").setAttribute("aria-label",["Expand parking results","Show all results","Show map"][level]);
  if (level===0 && !notes.hidden && trip.data) {
    setPanel(false, false);
  }
  updatePeek();
}
const handle=$("handle");
let dragStart=null;
function stopDrag(){
  dragStart=null;
  results.classList.remove("dragging");
  results.style.removeProperty("height");
}
function updatePeek(){
  const peek=$("peek");
  if (!mobile() || sheetLevel()!==0) return;
  peek.replaceChildren();
  const r=selected();
  if (!r) {
    peek.append(action(list.hasAttribute("aria-busy")?"Finding parking…":"Show results",()=>sheet(1)));
    return;
  }
  const info=action("",()=>{
    sheet(1);
    list.scrollTop=cards.children[selection.active].offsetTop;
  },"peek-summary");
  const label=make("span"), value=make("span",money(r.estimated_total_cad),"peek-price");
  label.append(make("strong",shortAddress(r)),make("small",routeDistance(r, selection.showDrive)));
  value.append(make("small",r.tax_extra?"+ tax":r.status==="confirm"?"Check signs":"est. total"));
  info.append(label,value);
  const nav=withIcon(action("",()=>directions(r),"primary"),"navigation");
  nav.setAttribute("aria-label","Get directions to "+shortAddress(r));
  peek.append(info,nav);
  if (r.event_sensitive || r.needs_check) peek.append(make("small",r.needs_check?"Check access or fees":"Check event rates","peek-notice"));
}
let swipe=null, ignoreTap=false;
function syncViewport(){
  stopDrag();
  const viewport=window.visualViewport;
  const keyboard=viewport && viewport.scale===1 && viewport.height<innerHeight*.78;
  document.body.classList.toggle("keyboard",!!keyboard);
  document.documentElement.style.setProperty("--viewport",keyboard?viewport.height+"px":"100dvh");
  if (mobile() && document.body.classList.contains("collapsed")) $("collapse").click();
  updatePeek();
}
function tabState(id){
  for (const button of document.querySelectorAll("nav button")) {
    if (button.id===id) button.setAttribute("aria-current","page");
    else button.removeAttribute("aria-current");
  }
}

function initSheet(handlers) {
  ({ selectRow, directions, setPanel } = handlers);
  $("down").onclick=()=>sheet(sheetLevel()-1);
  $("up").onclick=()=>sheet(sheetLevel()+1);
  handle.onkeydown=e=>{
    const position={ArrowUp:sheetLevel()+1,ArrowDown:sheetLevel()-1,Home:0,End:2}[e.key];
    if (position!==undefined){e.preventDefault();sheet(position);}
  };
  handle.onclick=e=>{if (!e.detail) sheet((sheetLevel()+1)%3);};
  handle.onpointerdown=e=>{
    if(e.button!==0 || dragStart)return;
    handle.setPointerCapture(e.pointerId);
    dragStart={id:e.pointerId,y:e.clientY,h:results.offsetHeight,t:e.timeStamp,last:e.clientY,speed:0};
  };
  handle.onpointermove=e=>{
    const d=dragStart;
    if (!d || d.id!==e.pointerId) return;
    const dt=e.timeStamp-d.t;
    if (dt>0) d.speed=(d.last-e.clientY)/dt;
    d.last=e.clientY;d.t=e.timeStamp;
    const delta=d.y-e.clientY;
    if (Math.abs(delta)<4 && !results.classList.contains("dragging"))return;
    results.classList.add("dragging");
    const max=innerHeight-$("filters").getBoundingClientRect().bottom-document.querySelector("header").offsetHeight;
    results.style.height=Math.max(76,Math.min(max,d.h+delta))+"px";
  };
  handle.onpointercancel=handle.onlostpointercapture=stopDrag;
  handle.onpointerup=e=>{
    const d=dragStart;
    if (!d || d.id!==e.pointerId)return;
    const dy=d.y-e.clientY;
    const speed=e.timeStamp-d.t<100?d.speed:0;
    const step=Math.abs(dy)>innerHeight*.50?2:Math.abs(dy)>36 || Math.abs(speed)>.34?1:0;
    sheet(Math.abs(dy)<5?(sheetLevel()+1)%3:sheetLevel()+Math.sign(dy)*step);
    stopDrag();
  };
  $("peek").onpointerdown=e=>{swipe=[e.clientX,e.clientY];ignoreTap=false;};
  $("peek").onpointercancel=()=>{swipe=null;};
  $("peek").onpointerup=e=>{
    if (!swipe || !selected()) return;
    const dx=e.clientX-swipe[0],dy=e.clientY-swipe[1];
    swipe=null;
    if (Math.abs(dx)>40 && Math.abs(dx)>Math.abs(dy)*1.4) {
      ignoreTap=true;
      selectRow((selection.active-Math.sign(dx)+options().length)%options().length);
    }
  };
  $("peek").addEventListener("click",e=>{if(ignoreTap && e.detail)e.stopPropagation();ignoreTap=false;},true);
  $("collapse").onclick=()=>{
    const hidden=document.body.classList.toggle("collapsed");
    $("collapse").setAttribute("aria-expanded",String(!hidden));
    $("collapse").setAttribute("aria-label",hidden?"Show sidebar":"Collapse sidebar");
    // Keep the same camera through the width transition.
    preserveCamera();
  };
  $("explore").onclick=()=>{
    if (!notes.hidden && trip.data) setPanel(false);
    sheet(sheetLevel()===2?1:0);
  };
  window.addEventListener("resize",syncViewport);
  window.visualViewport?.addEventListener("resize",syncViewport);
  for (const dlg of document.querySelectorAll("dialog")) {
    dlg.addEventListener("close",()=>{if(!document.querySelector("dialog[open]"))tabState("explore");});
    dlg.addEventListener("click",e=>{
      if (e.target!==dlg) return;
      const r=dlg.getBoundingClientRect();
      if(e.clientX<r.left||e.clientX>r.right||e.clientY<r.top||e.clientY>r.bottom)dlg.close();
    });
  }
  document.querySelector("nav").addEventListener("click",e=>{
    const b=e.target.closest("button");
    if (b && b.id!=="explore") tabState(b.id);
  });
  sheet(1);
}

export { initSheet, sheet, sheetLevel, updatePeek };
