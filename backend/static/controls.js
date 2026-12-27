"use strict";
const mobile = () => matchMedia("(max-width: 760px), (max-height: 540px)").matches;
const action = (label, run, cls = "link") => {
  const button = make("button", label, cls);
  button.type = "button";
  button.onclick = run;
  return button;
};
function message(text) {
  $("alert").querySelector("span").textContent = text;
  $("alert").hidden = false;
}
$("alert").querySelector("button").onclick = () => { $("alert").hidden = true; };
function panel(title) {
  $("panel-title").textContent = title;
  const content = $("panel-content");
  content.replaceChildren();
  if (!$("panel").open) $("panel").showModal();
  $("panel").scrollTop = 0;
  return content;
}
const store = {
  get(key, fallback, valid) {
    try {
      const raw = localStorage.getItem("parkio:v1:" + key);
      if (raw === null) return fallback;
      const value = JSON.parse(raw);
      if (valid(value)) return value;
    } catch (e) {
      message("Local storage could not be read. Check your browser settings.");
      return fallback;
    }
    message("Some saved settings are invalid. Defaults are in use.");
    return fallback;
  },
  set(key, value) {
    try {
      if (value === null) localStorage.removeItem("parkio:v1:" + key);
      else localStorage.setItem("parkio:v1:" + key, JSON.stringify(value));
      return true;
    } catch (e) {
      message("Unable to save on this device. Check available storage and privacy settings.");
      return false;
    }
  }
};
const systemTheme = matchMedia("(prefers-color-scheme: dark)");
$("theme").value = store.get("theme","system",v => ["dark","light","system"].includes(v));
function restyle() {
  const choice = $("theme").value;
  document.documentElement.dataset.theme = choice === "system" ? (systemTheme.matches ? "dark" : "light") : choice;
  redraw();
}
systemTheme.addEventListener("change", restyle);
$("theme").onchange = () => {store.set("theme",$("theme").value); restyle();};
restyle();

const defaultPrefs = {profile:"balanced",weights:{cost:35,walk:25,availability:25,drive:15}};
let preferences = store.get("preferences", defaultPrefs, p => p &&
  Array.from($("profile").options).some(o => o.value === p.profile) &&
  p.weights && Object.keys(p.weights).length===4 && Object.keys(defaultPrefs.weights).every(k =>
    Number.isFinite(p.weights[k]) && p.weights[k]>=0 && p.weights[k]<=100));
let filters = {}, driver = null, pendingDriver, driverRequest=0, privatePin = false, pendingFocus = "";
const presetChips = [
  ["Free parking",{budget:0}], ...[5,10,20].map(n=>["Under $" + n,{budget:n,under:true}]),
  ["5 min walk",{walk_minutes:5}],["10 min walk",{walk_minutes:10}],
  ["Street meters",{type:"street"}],["Parking lots",{type:"lot"}],["24/7",{open_24h:true}]
];
function chips() {
  const group = $("chips"), used = new Set();
  const scroll = group.scrollLeft;
  group.replaceChildren();
  const switchChip = (name, values, active) => {
    const b = action(name, () => {
      for (const k of Object.keys(values)) delete filters[k];
      if ("budget" in values) delete filters.under;
      if (!active) Object.assign(filters,values);
      chips(); search();
      Array.from(group.children).find(el=>el.textContent===name)?.focus({preventScroll:true});
    },"chip");
    b.setAttribute("aria-pressed",String(active));
    group.append(b);
  };
  for (const [name, values] of presetChips) {
    const on = Object.entries(values).every(([k,v]) => filters[k]===v)
      && (!("budget" in values) || !!values.under === !!filters.under);
    if (on) Object.keys(values).forEach(k=>used.add(k));
    switchChip(name,values,on);
  }
  const labels = {budget:(filters.under?"Under ":"Up to ")+money(filters.budget),
    walk_minutes:filters.walk_minutes+" min walk",walk_metres:filters.walk_metres+" m walk",
    height_m:"Height "+filters.height_m+" m",type:filters.type==="private"?"Public at private sites":"Parkades",known_price:"Priced only",card:"Card meters"};
  for (const [k,v] of Object.entries(filters)) if (!used.has(k) && k!=="under") switchChip(labels[k],{[k]:v},true);
  const n = Object.keys(filters).filter(k=>k!=="under").length;
  $("more").textContent = "Filters" + (n ? " ("+n+")" : "");
  if (n) group.prepend(action("Clear all",()=>{filters={};chips();search();},"chip clear"));
  group.scrollLeft = scroll;
}
for (const n of [2,5,10,15,20]) $("walk-presets").append(action(n+" min",()=>{$("minutes").value=n;},"chip"));
for (const [k,name] of Object.entries({cost:"Stay cost",walk:"Walking time",drive:"Drive distance",availability:"Availability · unavailable"})) {
  const label=make("label",name), control=make("input"), output=make("output");
  control.type="range"; control.min=0; control.max=100; control.id="weight-"+k;
  control.disabled = k==="availability";
  control.oninput=()=>{output.value=control.value;};
  label.append(control,output); $("weights").append(label);
}
$("profile").onchange=()=>{$("weights").hidden=$("profile").value!=="custom";};
function heightValue() {
  if (!$("height").disabled) return $("height").value===""?null:+$("height").value;
  if (!$("feet").value && !$("inches").value) return null;
  return Math.round((Number($("feet").value)*12 + Number($("inches").value))*25400)/1000000;
}
function setHeight(value) {
  const metric = $("units").value==="m";
  $("metric").hidden = $("height").disabled = !metric;
  document.querySelectorAll(".imperial").forEach(l=>l.hidden=metric);
  $("inches").disabled = $("feet").disabled = metric;
  $("height").value = value ?? "";
  const inches=Math.round(value/0.0254*1000)/1000;
  $("feet").value=value===null?"":Math.floor(inches/12);
  $("inches").value=value===null?"":(inches%12).toFixed(3);
}
$("units").onchange=()=>setHeight(heightValue());
const updateDriver=()=>{$("driver").textContent=pendingDriver?"Remove driving origin":"Use my location as driving origin";};
function fillForm(f) {
  $("budget").value=f.budget??""; $("bound").value=f.under?"under":"max";
  $("minutes").value=f.walk_minutes??""; $("metres").value=f.walk_metres??"";
  $("kind").value=f.type||"all"; $("open-day").checked=!!f.open_24h;
  $("known").checked=!!f.known_price; $("card").checked=!!f.card;
  $("units").value="m"; setHeight(f.height_m??null);
}
$("more").onclick=()=>{
  fillForm(filters);
  $("profile").value=preferences.profile; $("profile").onchange();
  for (const [k,v] of Object.entries(preferences.weights)) {
    const c=$("weight-"+k); c.value=v; c.oninput();
  }
  pendingDriver=driver; updateDriver();
  $("advanced").showModal(); $("advanced").scrollTop=0;
};
$("reset").onclick=()=>fillForm({});
$("custom").onsubmit=e=>{
  e.preventDefault();
  const f={};
  if ($("budget").value!=="") {
    f.budget=+$("budget").value;
    if ($("bound").value==="under") f.under=true;
  }
  if ($("minutes").value) f.walk_minutes=+$("minutes").value;
  if ($("metres").value) f.walk_metres=+$("metres").value;
  if ($("kind").value!=="all") f.type=$("kind").value;
  if ($("open-day").checked) f.open_24h=true;
  if ($("card").checked) f.card=true;
  if ($("known").checked) f.known_price=true;
  const height=heightValue();
  if (height!==null) {
    if (height<.1 || height>6) { $("inches").setCustomValidity("Enter a valid vehicle height."); $("inches").reportValidity(); return; }
    f.height_m=height;
  }
  const profile=$("profile").value;
  if (profile!==preferences.profile || profile==="custom") $("sort").value="value";
  preferences={profile,weights:Object.fromEntries(Object.keys(defaultPrefs.weights).map(k=>[k,+$("weight-"+k).value]))};
  store.set("preferences",preferences);
  filters=f; driver=pendingDriver; $("advanced").close(); chips(); search();
};
$("custom").oninput=()=> $("inches").setCustomValidity("");
function position(done, error) {
  if (!navigator.geolocation) return error("Location unavailable. Enter a venue or drop a pin.");
  navigator.geolocation.getCurrentPosition(p=>done({latitude:p.coords.latitude,longitude:p.coords.longitude}),
    ()=>error("Location unavailable or denied. Enter a venue or drop a pin."),{timeout:9000,maximumAge:30000});
}
$("driver").onclick=()=>{
  if (pendingDriver) {pendingDriver=null;updateDriver();return;}
  const n=++driverRequest;
  $("driver").textContent="Locating…";
  position(point=>{if (n===driverRequest) {pendingDriver=point;updateDriver();}},
    warning=>{if(n===driverRequest) $("driver").textContent=warning+" Retry";});
};
$("advanced").onclose=()=>{driverRequest++;$("inches").setCustomValidity("");};
$("locate").onclick=()=>{
  const n=searchNumber;
  position(point=>{
    if (n!==searchNumber) return;
    privatePin=true; where=point; pin=xy(point.latitude,point.longitude);
    chosenLabel=address.value=""; search();
  },message);
};
function sheet(position) {
  const level=Math.max(0,Math.min(2,position));
  document.body.dataset.sheet=level;
  $("down").disabled=level===0;
  $("up").disabled=level===2;
  $("handle").textContent=level===0?"Show parking":level===2?"Show map":"Parking options";
  if (level===2) closeTrip();
  if (mobile()) requestAnimationFrame(fit);
}
const sheetLevel=()=>Number(document.body.dataset.sheet);
$("down").onclick=()=>sheet(sheetLevel()-1);
$("up").onclick=()=>sheet(sheetLevel()+1);
let dragStart=null;
$("handle").onpointerdown=e=>{
  dragStart=e.clientY; $("handle").setPointerCapture(e.pointerId);
};
$("handle").onpointercancel=()=>dragStart=null;
$("handle").onpointerup=e=>{
  if (dragStart===null) return;
  const dy=dragStart-e.clientY;
  dragStart=null;
  if (Math.abs(dy)>18) sheet(sheetLevel()+Math.sign(dy)*(Math.abs(dy)>innerHeight*.48?2:1));
  else sheet((sheetLevel()+1)%3);
};
$("handle").onclick=e=>{if (e.detail===0) sheet((sheetLevel()+1)%3);};
function closeTrip(){
  $("filters").classList.remove("editing");
  $("trip").setAttribute("aria-expanded","false");
}
$("trip").onclick=()=>{
  if (sheetLevel()===2) sheet(1);
  $("trip").setAttribute("aria-expanded",String($("filters").classList.toggle("editing")));
};
$("collapse").onclick=()=>{
  const hidden=document.body.classList.toggle("collapsed");
  $("collapse").setAttribute("aria-expanded",String(!hidden));
  $("collapse").setAttribute("aria-label",hidden?"Show sidebar":"Collapse sidebar");
};
sheet(1);
chips();

function eventLine(parent, e) {
  line(parent,e.name,e.venue+" · "+distanceLabel(e.distance_m)+" away · "+e.start.replace("T"," ")+
    (e.end?" to "+e.end.replace("T"," "):" · end unknown")+". Demand and rates may change.");
  links(parent,["Source · updated "+e.updated.slice(0,10),e.source]);
}
function plannerContext() {
  const context=$("context"), picks=$("picks"), pager=$("pager");
  context.replaceChildren(); picks.replaceChildren(); pager.replaceChildren();
  for (const e of data.events) eventLine(context,e);
  if (data.options.length && data.options.every(o=>o.walk.minutes==null))
    line(context,"Walk unavailable.","Try a pin near a specific gate or street.");
  if (driver) line(context,"Drive distance","From your location. The drive radius still starts at the pin.");
  if (preferences.profile==="driving" && !driver) line(context,"Driving origin needed.","Set it in Filters. Only cost and walk are scored.");
  const awards=new Map();
  for(const [title, pick] of Object.entries(data.recommendations)) {
    if (!awards.has(pick.id)) awards.set(pick.id,{...pick,labels:[]});
    awards.get(pick.id).labels.push(title);
  }
  if(data.total){
    const info=action(data.supported+" comparable · "+(data.total-data.supported)+" to verify",()=>{
      const content=panel("How we compare parking");
      line(content,"",data.eligible_records+" matching records grouped into "+data.total+" stops. "+data.supported+
        " have comparable estimates. "+(data.total-data.priced)+" need a price check.");
      line(content,"","We group repeat addresses and keep distinct category winners. Known extra tax, limited access and unconfirmed hours exclude a stop from awards. Check signage at every location.");
      line(content,"Closest","Straight line to the destination. Walking times follow mapped streets at 80 m/min, including estimated gaps.");
      line(content,"Best Value",Object.entries(data.weights).filter(([,w])=>w>0)
        .map(([k,w])=>Math.round(w*100)+"% "+({cost:"stay cost",walk:"walk time",drive:"drive distance",availability:"availability"})[k]).join(" · ")||"Unavailable");
      line(content,"","Price map dots represent nearby sampled prices. Blank regions lack evidence. No live availability.");
      line(content,"","Map and list use this stay in Vancouver time. CAD estimates can exclude fees.");
    });
    context.append(info);
  }
  for (const a of awards.values()) {
    if (!options().some(o=>o.id===a.id)) picks.append(action(a.labels.join(" · ")+" "+money(a.total),
      ()=>search(0,a.id),"chip"));
  }
  if (data.offset) pager.append(action("Previous",()=>search(Math.max(0,data.offset-8))));
  if (data.offset+options().length<data.total)
    pager.append(action("Next results",()=>search(data.offset+options().length),"primary"));
}
function priceChart(r) {
  const group=make("details",undefined,"chart");
  group.append(make("summary","Compare arrival times"));
  const points=r.alternatives, totals=points.map(p=>p.total).filter(Number.isFinite);
  if(!totals.length){line(group,"","No supported price for these starts.");return group;}
  const lowest=Math.min(...totals), highest=Math.max(1,...totals);
  line(group,"Same location",data.duration_minutes+" min · lowest estimate "+money(lowest)+(r.tax_extra?" + tax":""));
  for (const p of points) {
    const available=Number.isFinite(p.total), chosen=!p.offset;
    const b=action("",()=>{if($("panel").open)$("panel").close();$("arrival").value=p.arrival;search(0,r.id);},"bar-row");
    const bar=make("meter");
    bar.max=highest; bar.value=p.total??0; bar.setAttribute("aria-label","Relative cost");
    b.disabled=chosen||!available;
    b.classList.toggle("lowest",p.total===lowest); b.classList.toggle("chosen",chosen);
    const day=p.arrival.slice(0,10)!==data.arrival.slice(0,10)?p.arrival.slice(5,10)+" ":"";
    b.append(make("span",day+clock(p.arrival)+(chosen?" · selected":"")+(p.boundary?" *":"")),bar,
      make("b",available?money(p.total):"—"));
    group.append(b);
  }
  line(group,"","Select a time to search again. * Listed band starts. A dash means the price or stay needs confirmation or falls outside filters.");
  return group;
}
function external(point,mode="driving",origin=null) {
  const to=p=>[p.latitude,p.longitude].map(n=>n.toFixed(7)).join(",");
  const dest=to(point);
  const google="https://www.google.com/maps/dir/?"+new URLSearchParams({api:1,destination:dest,travelmode:mode,...(origin?{origin:to(origin)}:{})});
  const apple="https://maps.apple.com/?"+new URLSearchParams({daddr:dest,dirflg:mode==="walking"?"w":"d",...(origin?{saddr:to(origin)}:{})});
  const waze="https://www.waze.com/ul?"+new URLSearchParams({ll:dest,navigate:"yes"});
  return [["Apple Maps",apple],["Google Maps",google],...(mode==="driving"?[["Waze",waze]]:[])];
}
function directions(r) {
  if(!r)return;
  const content=panel("Directions");
  line(content,"Parking",shortAddress(r)); line(content,"Entrance",r.details.entrance);
  line(content,"","This pin is approximate. Confirm the entrance, street side and gate hours.");
  const choose=drive=>{
    $("panel").close(); showDrive=drive;
    if(mobile()) sheet(0);
    updateRoute(); fit();
  };
  const buttons=make("div",undefined,"actions");
  if(r.road_path?.length)buttons.append(action(r.driver_path?"Drive from my location":"Drive from pin",()=>choose(true),"primary"));
  else line(content,"","Drive route unavailable. Try a nearby street or use external directions.");
  if(r.walk.path?.length) buttons.append(action("Walk to pin",()=>choose(false)));
  else line(content,"","Walking estimate unavailable. Use pedestrian directions below.");
  content.append(buttons);
  line(content,"Drive to parking","Open a navigation app.");
  links(content,...external(r));
  line(content,"Walk from parking","To "+short(data.destination.label));
  links(content,...external(data.destination,"walking",r));
  line(content,"","External links send route endpoints to the selected provider.");
}
$("nav-open").onclick=()=>directions(selected());

$("slide-chips").onclick=()=>{
  const strip=$("chips");
  strip.scrollLeft=strip.scrollLeft+strip.clientWidth>=strip.scrollWidth-3?0:strip.scrollLeft+strip.clientWidth*.75;
};
$("chips").onscroll=()=>{
  const strip=$("chips");
  $("slide-chips").textContent=strip.scrollLeft+strip.clientWidth>=strip.scrollWidth-3?"‹":"›";
};
