import { request } from "./api.js";
import { chips, rankingInput } from "./controls.js";
import { distanceLabel, external, money, monthKey, shortAddress, stamp } from "./format.js";
import { centerCar, placePin, redraw, xy } from "./map.js";
import { sheet } from "./sheet.js";
import { options, selected, trip } from "./state.js";
import { store } from "./storage.js";
import {
  $, action, address, cards, field, glyph, line, links, make, message, mobile, panel,
  withIcon,
} from "./ui.js";

let search;

const validPoint=p=>p && Number.isFinite(p.latitude) && Number.isFinite(p.longitude) &&
  p.latitude>=49.254 && p.latitude<=49.325 && p.longitude>=-123.177 && p.longitude<=-123.076;
const pointOf=p=>({latitude:p.latitude,longitude:p.longitude});
const isPlace=p=>validPoint(p) && typeof p.label==="string" && p.label.length<=180;
const recentPlaces=()=>store.get("recent",[],a=>Array.isArray(a)&&a.every(isPlace)).slice(0,6);
const favourites=()=>store.get("favourites",[],a=>Array.isArray(a)&&a.every(isPlace));
function recordRecent(d) {
  const place={...pointOf(d),label:d.label,pin:d.source==="pin"};
  store.set("recent",[place,...recentPlaces().filter(p=>p.label!==d.label)].slice(0,6));
}
function syncSaved(){
  const saved=new Set(favourites().map(p=>p.parking).filter(Boolean));
  [...cards.children].forEach((row,i)=>{
    const btn=row.querySelector(".bookmark");
    if(!btn)return;
    const r=options()[i], on=saved.has(r.id);
    btn.classList.toggle("is-saved",on);
    btn.title=on?"Manage saved parking":"Save parking";
    btn.setAttribute("aria-label",btn.title+" · "+shortAddress(r));
    btn.onclick=on?savedPanel:()=>savePlace(r);
  });
}
function savePlace(r) {
  if (!r&&!trip.data) return message("Search for a destination first.");
  const d=r||trip.data.destination;
  const c=panel("Save a favourite");
  line(c,"",r?shortAddress(r):d.label);
  const name=field(c,"Name","place-name",r?shortAddress(r):d.label,"text",100);
  const presets=make("div",undefined,"presets");
  for(const n of ["Home","Work","University"]) presets.append(action(n,()=>name.value=n,"chip"));
  c.append(presets);
  line(c,"","Stored only in this browser. Use a name you recognize.");
  c.append(action("Save favourite",()=>{
    const label=name.value.trim(); if(!label){name.focus();return;}
    const item={...pointOf(d),label,pin:true,parking:r?.id||null};
    if(store.set("favourites",[item,...favourites().filter(p=>p.label!==label)].slice(0,60))) {
      savedPanel();
      const notice=make("p","Saved "+label,"success");
      notice.setAttribute("role","status");notice.prepend(glyph("check"));
      $("panel-content").prepend(notice);
    }
  },"primary"));
}
function reusePlace(p) {
  $("panel").close();
  trip.privatePin=!!p.pin; trip.userSearched=true;
  if (p.pin) {
    placePin(p); trip.where=pointOf(p);
    address.value=trip.chosenLabel="";
  } else {
    address.value=trip.chosenLabel=p.label; trip.where={address:p.label};
  }
  search(0,p.parking||"");
}
function savedPanel(){
  syncSaved();
  const c=panel("Saved places");
  const save=withIcon(action("Save current destination",()=>savePlace(null),"primary"),"bookmark");
  save.disabled=!trip.data;
  c.append(save);
  const all=favourites(),recent=recentPlaces();
  const groups=[
    ["Saved parking","bookmark",all.filter(p=>p.parking),all,"favourites","Use the bookmark on a parking card to save a spot."],
    ["Favourite destinations","pin",all.filter(p=>!p.parking),all,"favourites","Save your destination above to return to it later."],
    ["Recent searches","clock",recent,recent,"recent","Your recent searches will appear here."]
  ];
  for(const [title,icon,items,source,key,empty] of groups){
    c.append(make("h3",title));
    if(!items.length) c.append(make("p",empty,"empty-note"));
    for(const item of items){
      const row=make("div",undefined,"saved-row");
      const open=withIcon(action(item.label,()=>reusePlace(item)),icon);
      const remove=withIcon(action("",()=>{
        store.set(key,source.filter(x=>x!==item));savedPanel();
      },"remove"),"x");
      remove.setAttribute("aria-label","Remove "+item.label);
      row.append(open,remove);c.append(row);
    }
    if(items.length)c.append(action("Clear "+title.toLowerCase(),()=>{
      const keep=source.filter(x=>!items.includes(x));store.set(key,keep.length?keep:null);savedPanel();
    },"link danger"));
  }
  line(c,"","Private to this browser. GPS destinations stay out of recent searches.");
}
function shareSearch(){
  if($("panel").open)$("panel").close();
  if(!trip.data) return message("Run a search before sharing.");
  if(trip.privatePin) return message("Private locations are excluded. Enter a public destination to share.");
  const params=new URLSearchParams({at:trip.data.arrival,stay:trip.data.duration_minutes,radius:$("radius").value,
    order:trip.data.sort,event:trip.data.event_parking?"1":"0",filters:JSON.stringify(trip.data.filters)});
  if(trip.where.address) params.set("place",trip.where.address);
  else {params.set("lat",trip.data.destination.latitude);params.set("lon",trip.data.destination.longitude);}
  if(selected()) params.set("spot",selected().id);
  const url=location.origin+location.pathname+"#"+params;
  const c=panel("Share this search");
  line(c,"","Includes the destination, filters, arrival and selected parking. The recipient needs ParkIO running at the same local address.");
  const input=field(c,"Search link","share-url",url,"text",2048);
  input.readOnly=true;
  c.append(action("Copy link",async()=>{
    try {await navigator.clipboard.writeText(url); $("panel").close(); message("Link copied.");}
    catch {input.select();line(c,"","Copy the selected link with your keyboard.");}
  },"primary"));
}
function restoreShare(){
  if(!location.hash)return;
  const params=new URLSearchParams(location.hash.slice(1)),get=k=>params.get(k);
  try {
    const allowed=["at","stay","radius","order","event","filters","place","lat","lon","spot"];
    if(location.hash.length>2048||[...params.keys()].some(k=>!allowed.includes(k)||params.getAll(k).length!==1))
      throw Error();
    const at=get("at"),place=get("place"), point={latitude:+get("lat"),longitude:+get("lon")};
    if(!/^202[67]-\d\d-\d\dT\d\d:\d\d$/.test(at) || new Date(at+"Z").toISOString().slice(0,16)!==at ||
      !["0","1"].includes(get("event")) || (place ? (place.length>180||place.trim().length<2||params.has("lat")||params.has("lon")) : !validPoint(point)) ||
      (get("spot")&&!/^[a-z0-9_~-]{1,150}$/i.test(get("spot")))) throw Error();
    const values={duration:get("stay"),radius:get("radius"),sort:get("order")};
    for(const [k,v] of Object.entries(values)) if(!Array.from($(k).options).some(o=>o.value===v))throw Error();
    const f=JSON.parse(get("filters")||"{}");
    if(!f||Array.isArray(f)||typeof f!=="object") throw Error();
    const bounds={height_m:[.1,6],walk_metres:[0,20000],budget:[0,10000],walk_minutes:[0,300]};
    for (const [k,v] of Object.entries(f)) {
      if(Object.hasOwn(bounds,k)){
        if (!Number.isFinite(v)||v<bounds[k][0]||v>bounds[k][1]||(k.startsWith("walk")&&!Number.isInteger(v))||
            (k==="budget" && Math.abs(Math.round(v*100)-v*100)>1e-7)) throw Error();
      } else if(k==="type" ? !["street","lot","parkade","private"].includes(v) : !["card","known_price","open_24h","under"].includes(k)||v!==true)throw Error();
    }
    if (f.under && f.budget===undefined)throw Error();
    for(const [k,v] of Object.entries(values))$(k).value=v;
    $("arrival").value=at;$("event").checked=get("event")==="1";
    trip.filters=f;chips();trip.pendingFocus=get("spot")||"";
    if(place){trip.where={address:place};address.value=trip.chosenLabel=place;}
    else {placePin(point, false);trip.where=point;address.value=trip.chosenLabel="";}
  }catch{message("Invalid shared search. Opening the default destination.");}
  history.replaceState(null,"",location.pathname);
}

const validCost=n=>n===null||Number.isFinite(n)&&n>=0;
const validTimestamp=t=>Number.isFinite(t) && Number.isFinite(new Date(t).getTime());
const isActive=s=>isPlace(s)&&isPlace(s.destination)&&typeof s.id==="string"&&
  validTimestamp(s.start)&&validTimestamp(s.end)&&s.end>s.start&&s.end-s.start<=86400000&&
  validCost(s.cost)&&Array.isArray(s.reminders)&&Array.isArray(s.sent)&&
  [...s.reminders,...s.sent].every(n=>[30,15,10,5,0].includes(n))&&
  ["meter","note","level","stall"].every(k=>typeof s[k]==="string"&&s[k].length<=280)&&
  (s.compare===null || (s.compare && Number.isFinite(s.compare.difference_cad)&&validCost(s.compare.reference_cost)));
let session=store.get("session",null,isActive);
const historyRows=()=>store.get("history",[],a=>Array.isArray(a)&&a.every(s=>s&&typeof s.id==="string"&&
  typeof s.label==="string"&&/^\d{4}-\d\d$/.test(s.month)&&validCost(s.cost)&&validCost(s.actual)&&
  validCost(s.minutes)&&validCost(s.walk)&&validCost(s.saved)));
function untilExpiry(s){
  const left=s.end-Date.now();
  if(left<=0)return "Timer ended";
  return Math.ceil(left/60000)+" min left";
}
function tick(){
  const b=$("session");
  b.classList.toggle("running",!!session);
  const label=session?untilExpiry(session):"My Parking";
  if ($("session-label").textContent!==label) $("session-label").textContent=label;
  b.classList.toggle("ending",!!session && session.end-Date.now()<=900000);
  if(!session)return;
  const remaining=session.end-Date.now();
  if($("countdown") && $("panel").open) paintTimer(session);
  const due=session.reminders.filter(n=>!session.sent.includes(n)&&remaining<=n*60000&&n*60000<session.end-session.start);
  if(!due.length)return;
  session.sent.push(...due);
  store.set("session",session);
  if(remaining<=0 && !due.includes(0))return;
  const text=remaining<=0?"Your parking timer has ended. Check your ticket.":"Parking reminder · "+untilExpiry(session);
  message(text);
  if($("panel").open)line($("panel-content"),"",text);
  if(session.notify && window.Notification?.permission==="granted") {
    try {new Notification("ParkIO",{body:text,tag:"parkio-expiry"});}
    catch{message(text+" · Browser alerts unavailable.");}
  }
}
function reminderFields(c,draft) {
  c.append(make("h3","Reminders"));
  const area=make("div",undefined,"presets");
  for(const n of [30,15,10,5,0]){
    const b=action(n?n+" min":"At expiry",()=>{
      draft.reminders=draft.reminders.includes(n)?draft.reminders.filter(x=>x!==n):[...draft.reminders,n];
      b.setAttribute("aria-pressed",draft.reminders.includes(n));
    },"chip");
    b.setAttribute("aria-pressed",draft.reminders.includes(n));area.append(b);
  }
  c.append(area);
  const allow=action(draft.notify?"Disable browser alerts":"Enable browser alerts",async()=>{
    if(draft.notify) {draft.notify=false;allow.textContent="Enable browser alerts";return;}
    try {
      draft.notify=!!window.Notification && await Notification.requestPermission()==="granted";
    } catch {draft.notify=false;}
    allow.textContent=draft.notify?"Disable browser alerts":"Use in-app alerts · browser unavailable";
  });
  c.append(allow);
  line(c,"","Keep ParkIO open for reminders. Sleeping devices can delay them. The timer cannot verify a payment or violation.");
}
function editSession(source, editing){
  const draft=JSON.parse(JSON.stringify(source));
  const c=panel(editing?"Edit parking":"Park here");
  line(c,"",draft.label+" · "+(draft.cost===null?"Price unconfirmed":money(draft.cost)+" estimated"));
  if(draft.unavailable)line(c,"","Rate recheck unavailable. Verify this stay at the meter or gate.");
  line(c,"","Start "+stamp(draft.start)+" · Vancouver time. Check your ticket before setting the timer.");
  const form=make("form"),grid=make("div",undefined,"form-grid");
  const duration=field(grid,"Total minutes","session-length",(draft.end-draft.start)/60000,"number");
  duration.required=true;duration.min=1;duration.max=1440;
  field(grid,"Meter / zone","session-meter",draft.meter,"text",32);
  field(grid,"Parking level","session-level",draft.level,"text",32);
  field(grid,"Stall","session-stall",draft.stall,"text",32);
  form.append(grid);field(form,"Private note","session-note",draft.note,"text",280);
  reminderFields(form,draft);
  const note=make("p","Saved on this device. Only completed sessions enter history.");
  duration.oninput=()=>{note.textContent="Changing the duration clears the original cost estimate and comparison.";};
  form.append(note);
  const submit=make("button",editing?"Save changes":"Start parking","primary");
  submit.type="submit";form.append(submit);c.append(form);
  form.onsubmit=e=>{
    e.preventDefault();
    if ((editing&&session?.id!==draft.id)||(!editing&&session)){parkingPanel();return;}
    const end=draft.start+Number(duration.value)*60000;
    if(end!==draft.end){draft.cost=null;draft.compare=null;draft.sent=[];}
    draft.end=end;
    for (const k of ["level","stall","meter","note"])draft[k]=$("session-"+k).value.trim();
    if(store.set("session",draft)){session=draft;tick();parkingPanel();redraw();}
    else line(form,"","Could not save this session. Check local storage.");
  };
}
async function beginParking(r){
  if(session){parkingPanel();return;}
  const original=trip.data, now=Date.now(), n=trip.revision;
  const draft={id:now+"-"+r.id, ...pointOf(r),label:shortAddress(r), destination:{...pointOf(trip.data.destination),label:trip.data.destination.label},
    start:now,end:now+trip.data.duration_minutes*60000,walk:r.walk.metres??null,cost:null,compare:null,
    level:"",stall:"",meter:r.payment_zone||"",note:"",reminders:[15,0],sent:[],notify:false};
  const c=panel("Checking the current rate");
  line(c,"","Rechecking this parking location for a stay starting now.");
  try{
    const current=await request("/api/search",{...trip.where,view:"planner",focus:r.id,
      ...rankingInput(), sort:original.sort, event:original.event_parking?"event":"unknown",duration_minutes:original.duration_minutes,
      radius_km:+$("radius").value,filters:original.filters,limit:1});
    const match=current.options.find(o=>o.id===r.id);
    draft.start=current.arrival_epoch*1000; draft.end=current.departure_epoch*1000;
    if(match){draft.cost=match.tax_extra?null:match.estimated_total_cad;draft.compare=match.comparison??null;}
  }catch {draft.cost=null;draft.unavailable=true;}
  if($("panel").open && c.firstChild?.textContent.startsWith("Rechecking") && n===trip.revision && !session)editSession(draft,false);
}
function paintTimer(s) {
  const left=Math.max(0,s.end-Date.now());
  const n=Math.ceil(left/1000), h=Math.floor(n/3600);
  const text=[h,Math.floor(n/60)%60,n%60].map(x=>String(x).padStart(2,"0")).join(":");
  const count=$("countdown");
  count.textContent=text;
  count.parentNode.classList.toggle("ending",left<=900000);
  $("timer-state").textContent=left>900000?"Time remaining":left>0?"Ending soon":"Timer ended";
  $("timer-progress").value=Math.min(1,left/(s.end-s.start));
}
function parkingPanel(){
  const c=panel("My parking");
  const s=session;
  if(s) {
    const timer=make("div",undefined,"timer");
    const state=make("span"), count=make("strong"), meter=make("progress");
    state.id="timer-state";count.id="countdown";meter.id="timer-progress";
    count.setAttribute("role","timer");
    meter.setAttribute("aria-label","Time remaining");
    timer.append(state,count,meter,make("b",s.label));
    c.append(timer);paintTimer(s);
    const summary=make("dl",undefined,"visit");
    const fact=(name,value)=>summary.append(make("dt",name),make("dd",value));
    fact("Started",stamp(s.start));fact("Ends",stamp(s.end));
    fact("Estimate",s.cost===null?"Check posted prices":money(s.cost)+" CAD");
    for(const k of ["level","stall","meter","note"]) if(s[k]) fact(k[0].toUpperCase()+k.slice(1),s[k]);
    c.append(summary);
    line(c,"",s.compare?.explanation);
    line(c,"","Keep ParkIO open for reminders. This timer cannot extend payment.");
    const find=action("Find my car",()=>{
      $("panel").close(); if(mobile())sheet(0);
      centerCar(xy(s.latitude,s.longitude));
      message("Your saved car is marked C. Confirm your stall and level.");
    },"primary");
    const tools=make("div",undefined,"actions");
    tools.append(find,action("Edit session",()=>editSession(s,true)));
    c.append(tools);line(c,"Walk back to your car","From your current location");
    links(c,...external(s,"walking"));
    line(c,"Walk to destination",s.destination.label);
    links(c,...external(s.destination,"walking",s));
    const actual=field(c,"Actual payment in CAD (optional)","actual","","number");
    actual.min=0;actual.max=10000;actual.step=".01";
    c.append(action("End session",()=>{
      if (!actual.reportValidity() || session?.id!==s.id)return;
      const entry={id:s.id,label:s.label,month:monthKey(s.start),cost:s.cost,walk:s.walk,
        saved:s.compare?Math.max(0,s.compare.difference_cad):null,
        reference:s.compare?.reference_id??null,referenceCost:s.compare?.reference_cost??null,
        actual:actual.value===""?null:+actual.value,minutes:Math.max(0,Math.round((Date.now()-s.start)/60000))};
      if(store.set("history",[entry,...historyRows().filter(x=>x.id!==s.id)]) && store.set("session",null)){
        session=null;tick();redraw();parkingPanel();
      }
    },"outline finish"));
    c.append(action("Delete without recording",()=>{
      if(store.set("session",null)){session=null;tick();redraw();parkingPanel();}
    },"link danger"));
  } else {
    const empty=make("div",undefined,"empty");
    empty.append(glyph("car"),make("h3","No active parking session"));
    line(empty,"","Choose Park here on a result to start a timer and save your level, stall and notes on this device.");
    empty.append(action("Explore parking",()=>{$("panel").close();if(mobile())sheet(1);},"primary"));
    c.append(empty);
  }
  analytics(c);
}
function analytics(c){
  const rows=historyRows();
  if(!rows.length)return;
  c.append(make("h3","Completed stays · "+rows.length));
  const numbers=(a,k)=>a.map(r=>r[k]).filter(Number.isFinite);
  const sum=(a,k)=>numbers(a,k).reduce((x,y)=>x+Math.round(100*y),0)/100;
  const total=(a,k)=>numbers(a,k).length?money(sum(a,k)):"—";
  const average=(k,fmt)=>numbers(rows,k).length?fmt(sum(rows,k)/numbers(rows,k).length):"—";
  line(c,"Estimates",total(rows,"cost")+" spent · "+total(rows,"saved")+" saved");
  line(c,"Confirmed payments",total(rows,"actual")+" across "+numbers(rows,"actual").length+" stays");
  line(c,"Averages",average("cost",money)+" · "+average("walk",distanceLabel)+" walk · "+average("minutes",x=>Math.round(x)+" min")+" parked");
  const counts=new Map();
  for (const r of rows)counts.set(r.label,(counts.get(r.label)||0)+1);
  line(c,"Most used",[...counts].sort((a,b)=>b[1]-a[1]).slice(0,3).map(([k,n])=>k+" ("+n+")").join(", "));
  const t=make("table"), header=t.insertRow();
  for (const key of ["Month","Estimate","Actual","Saved"])header.append(make("th",key));
  for (const month of [...new Set(rows.map(r=>r.month))].sort().reverse()){
    const group=rows.filter(r=>r.month===month), tr=t.insertRow();
    for(const v of [month,total(group,"cost"),total(group,"actual"),total(group,"saved")])tr.insertCell().textContent=v;
  }
  c.append(t);
  line(c,"","Estimated savings compare positive differences with the shortest comparable walk at check-in for the same stay and filters. Missing amounts are omitted. Duration uses elapsed time.");
  c.append(action("Clear completed history",()=>{store.set("history",null);parkingPanel();},"link danger"));
}

function initPersonal(onSearch) {
  search = onSearch;
  $("saved").onclick=savedPanel;
  $("share").onclick=shareSearch;
  $("session").onclick=parkingPanel;
  window.addEventListener("storage",e=>{
    if(e.key==="parkio:v1:favourites"||e.key===null)syncSaved();
    if(e.key==="parkio:v1:session"||e.key===null){session=store.get("session",null,isActive);tick();redraw();}
  });
  setInterval(tick,1000);
  document.addEventListener("visibilitychange",tick);
  tick();
  // Following another search link while ParkIO is already open must re-validate it.
  window.addEventListener("hashchange",()=>{if(location.hash)location.reload();});
}

export {
  beginParking, favourites, initPersonal, recentPlaces, recordRecent, restoreShare,
  reusePlace, savePlace, session, shareSearch, syncSaved, validPoint, validTimestamp,
};
