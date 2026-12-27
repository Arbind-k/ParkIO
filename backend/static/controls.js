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

const defaultPrefs = {profile:"balanced",minutesPerDollar:4,weights:{cost:35,walk:25,availability:25,drive:15}};
let preferences = store.get("preferences", defaultPrefs, p => p &&
  Array.from($("profile").options).some(o => o.value === p.profile) &&
  p.weights && Object.keys(p.weights).length===4 && Object.keys(defaultPrefs.weights).every(k =>
    Number.isFinite(p.weights[k]) && p.weights[k]>=0 && p.weights[k]<=100));
// Earlier saved preferences do not have this field. Migrate in memory only.
if (!Number.isInteger(preferences.minutesPerDollar) || preferences.minutesPerDollar<1 || preferences.minutesPerDollar>30) {
  preferences={...preferences,minutesPerDollar:defaultPrefs.minutesPerDollar};
}
function rankingInput() {
  const {profile,weights,minutesPerDollar}=preferences;
  return {profile, ...(profile==="custom"?{weights}:{}),
    ...(profile==="balanced"?{minutes_per_dollar:minutesPerDollar}:{})};
}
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
function walkPreference(n) {
  const short=data?.value_policy?.short_walk ?? 8, long=data?.value_policy?.long_walk ?? 15;
  const span=m=>[Math.floor(m)?Math.floor(m)+" min":"",m%1?Math.round(m%1*60)+" sec":""].filter(Boolean).join(" ");
  return "For each $1 saved, allow "+span(n)+" of extra walking on short trips. After "+short+
    " min, allow "+span(n/2)+" per $1. After "+long+" min, allow "+span(n/4)+" per $1.";
}
$("tolerance").oninput=()=>{
  const n=+$("tolerance").value;
  $("tolerance-label").value=n+" min";
  $("tolerance").setAttribute("aria-valuetext",n+(n===1?" minute":" minutes")+" per dollar");
  $("tolerance-hint").textContent=walkPreference(n);
  $("use-default-walk").hidden=n===defaultPrefs.minutesPerDollar;
};
$("use-default-walk").onclick=()=>{
  $("tolerance").value=defaultPrefs.minutesPerDollar;
  $("tolerance").oninput();
  $("tolerance").focus();
};
$("profile").onchange=()=>{
  $("weights").hidden=$("profile").value!=="custom";
  $("walk-choice").hidden=$("profile").value!=="balanced";
};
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
  $("tolerance").value=preferences.minutesPerDollar; $("tolerance").oninput();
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
  const minutesPerDollar=+$("tolerance").value;
  preferences={profile,minutesPerDollar,weights:Object.fromEntries(Object.keys(defaultPrefs.weights).map(k=>[k,+$("weight-"+k).value]))};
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
    privatePin=true; manualView=false; where=point; pin=xy(point.latitude,point.longitude);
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
  // The canvas resize observer updates the view after layout.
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
  $("search-counts").hidden=!data.total;
  $("search-counts").textContent=data.priced+" of "+data.total+" parking options have a price estimate.";
  const n=data.value_policy?.minutes_per_dollar;
  $("value-info").textContent=n ?
    walkPreference(n)+" Adjust this under Filters. Your parking price stays the same." :
    "Best Value uses your selected preferences. "+Object.entries(data.weights).filter(([,w])=>w>0)
      .map(([k,w])=>Math.round(w*100)+"% "+({cost:"stay cost",walk:"walking time",drive:"drive distance",availability:"availability"})[k]).join(" · ");
  for (const a of awards.values()) {
    if (!options().some(o=>o.id===a.id)) picks.append(action(a.labels[0]+" · "+shortMoney(a.total)+
      (a.walk_minutes==null?"":" · "+a.walk_minutes+" min"),
      ()=>search(0,a.id),"chip"));
  }
  const size=data.page_size || 10;
  if (data.offset) pager.append(action("Previous",()=>search(Math.max(0,data.offset-size))));
  if (data.offset+options().length<data.total)
    pager.append(action("Show more",loadMore,"primary"));
  if (options().length>size) pager.append(action("Back to top",()=>{
    list.scrollTop=0;
    cards.querySelector(".select")?.focus({preventScroll:true});
  }));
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
    const b=action("",()=>{if($("panel").open)$("panel").close();tryArrival(p.arrival,r.id);},"bar-row");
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
    updateRoute(); requestAnimationFrame(()=>fit());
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

// Hold edits locally until Update prices. Use the same Vancouver wall time
// as the server, regardless of the browser's time zone. UTC here is only a
// calendar arithmetic helper. The backend validates actual clock changes.
function vancouverNow() {
  return formatInstant(Date.now(),"sv-SE",{
    year:"numeric",month:"2-digit",day:"2-digit",hour:"2-digit",minute:"2-digit",hourCycle:"h23"
  }).replace(" ","T");
}
function addWallMinutes(value,n) {
  return new Date(Date.parse(value+"Z")+n*60000).toISOString().slice(0,16);
}
function tripDay(iso) {
  const day=iso.slice(0,10), now=vancouverNow();
  if (day===now.slice(0,10)) return "Today";
  if (day===addWallMinutes(now,1440).slice(0,10)) return "Tomorrow";
  return new Date(day+"T12:00Z").toLocaleDateString("en-CA",{month:"short",day:"numeric",timeZone:"UTC"});
}
function syncTrip() {
  const value=$("arrival").value;
  if (!value) return;
  const day=tripDay(value), time=clock(value);
  for (const id of ["mobile-arrival","open-time"]) {
    const btn=$(id);
    btn.textContent=day+" · "+time;
    btn.setAttribute("aria-label","Change Vancouver arrival, "+day+" at "+time);
  }
  const stay=$("duration").selectedOptions[0].textContent, order=$("sort").selectedOptions[0].textContent;
  const shortStay=stay.replace(/ hours?$/,"h").replace(" min","m");
  const stayText=make("span",shortStay+" · ","trip-duration");
  $("trip").replaceChildren(stayText,document.createTextNode(order+" ▾"));
  $("trip").setAttribute("aria-label","Edit trip, "+stay+", "+$("radius").value+" km, "+order);
}
const timeDay=$("time-date"), timeHour=$("time-hour"), timeMinute=$("time-minute");
timeDay.min=$("arrival").min.slice(0,10);
timeDay.max=$("arrival").max.slice(0,10);
for (let h=1;h<=12;h++) timeHour.add(new Option(h,h));
for (let m=0;m<60;m++) timeMinute.add(new Option(String(m).padStart(2,"0"),m));
for (const o of $("duration").options) $("time-duration").add(o.cloneNode(true));
function setPeriod(pm) {
  $("time-am").setAttribute("aria-pressed",String(!pm));
  $("time-pm").setAttribute("aria-pressed",String(pm));
}
function timeDraft() {
  if (!timeDay.value || !timeDay.validity.valid) return "";
  const h=Number(timeHour.value)%12+($("time-pm").getAttribute("aria-pressed")==="true"?12:0);
  return timeDay.value+"T"+String(h).padStart(2,"0")+":"+timeMinute.selectedOptions[0].textContent;
}
// The week follows the selected Vancouver calendar date, even on devices
// in other time zones. The date field remains available for any other week.
let weekStart="", compareContext=null, quoteTimer, quoteController, quoteVersion=0;
function dayText(day,options) {
  return new Date(day+"T12:00Z").toLocaleDateString("en-CA",{...options,timeZone:"UTC"});
}
function updateWeek(now,day) {
  const today=now.slice(0,10);
  const span=$("date-week");
  if (!weekStart || day<weekStart || day>addWallMinutes(weekStart+"T12:00",6*1440).slice(0,10)) {
    weekStart=day>=today && day<=addWallMinutes(now,6*1440).slice(0,10)?today:day;
    const lastStart=addWallMinutes(timeDay.max+"T12:00",-6*1440).slice(0,10);
    if (weekStart>lastStart) weekStart=lastStart;
    span.replaceChildren();
    for (let i=0;i<7;i++) {
      const iso=addWallMinutes(weekStart+"T12:00",i*1440).slice(0,10);
      const b=action("",()=>{timeDay.value=iso;previewTime();},"date-pick");
      b.dataset.day=iso;
      b.setAttribute("aria-label",dayText(iso,{weekday:"long",month:"long",day:"numeric",year:"numeric"}));
      b.append(make("span",dayText(iso,{weekday:"short"})),make("b",String(+iso.slice(-2))));
      span.append(b);
    }
  }
  for (const button of span.children) button.setAttribute("aria-pressed",String(button.dataset.day===day));
}
function stopQuote() {
  ++quoteVersion;
  clearTimeout(quoteTimer);
  quoteController?.abort();
  quoteController=null;
}
function compareDraft(draft,duration) {
  stopQuote();
  const entry=compareContext, output=$("time-quote");
  output.hidden=!entry || !draft;
  output.replaceChildren();
  if (!entry || !draft) return;
  const {row,base,input}=entry;
  entry.match=false;
  const apply=$("time-apply");
  apply.textContent="Update prices";
  function quote(item) {
    const comparable=canCompare(item), same=item?.id===row?.id && !!row;
    entry.match=same;
    apply.disabled=false;
    apply.textContent="Update prices";
    const info=make("span",same?shortAddress(row):"Other parking");
    const total=make("strong");
    if (same && comparable) {
      total.textContent=shortMoney(item.estimated_total_cad)+" total";
      if (duration===base.duration_minutes && canCompare(row)) {
        const difference=(Math.round(row.estimated_total_cad*100)-Math.round(item.estimated_total_cad*100))/100;
        if (difference>0) total.textContent+=" · Save "+shortMoney(difference);
        else if (difference<0) total.textContent+=" · "+shortMoney(-difference)+" more";
        else total.textContent+=" · Same price";
      }
      if (item.estimated_total_cad===0) info.textContent+=" · Check signs";
      if (item.event_sensitive) info.textContent+=" · Check event rates";
      apply.textContent="Try "+clock(draft);
    } else if (same) {
      total.textContent="Confirm the price or access here.";
    } else {
      info.textContent=row?"No matching price at this spot.":"Choose a time to search.";
      total.textContent=comparable?"Nearby from "+shortMoney(item.estimated_total_cad):"Check other parking";
      apply.textContent="See parking";
    }
    output.replaceChildren(info,total);
  }
  if (row && duration===base.duration_minutes) {
    if (draft===base.arrival) {quote(row);return;}
    const known=row.alternatives?.find(s=>s.arrival===draft);
    if (known && Number.isFinite(known.total)) {quote({...row,estimated_total_cad:known.total});return;}
  }
  // Use the same filters and search engine for any custom minute or date.
  // An obsolete reply cannot replace the most recent edit.
  apply.disabled=true;
  apply.textContent="Checking…";
  output.textContent="Checking this stay…";
  const version=quoteVersion;
  quoteTimer=setTimeout(async()=>{
    const controller=new AbortController();
    quoteController=controller;
    try {
      const response=await request("/api/search",{...input,offset:0,limit:1,focus:row?.id || "",
        arrival:draft,duration_minutes:duration},controller.signal);
      if (version!==quoteVersion) return;
      if (data!==base) {
        output.textContent="Your trip changed. Reopen the comparison.";
        return;
      }
      const found=response.options.find(o=>o.id===row?.id);
      const nearby=response.recommendations?.Cheapest;
      quote(found || (nearby?{id:nearby.id,estimated_total_cad:nearby.total}:null));
    } catch (err) {
      if (version!==quoteVersion || err.name==="AbortError") return;
      apply.disabled=false;
      apply.textContent="Check parking";
      output.textContent=err.name==="TypeError"?"Couldn’t check the price. Try again.":err.message;
    }
  },220);
}
function previewTime() {
  const draft=timeDraft(), now=vancouverNow();
  const tomorrow=addWallMinutes(now,1440).slice(0,10);
  $("time-today").setAttribute("aria-pressed",String(timeDay.value===now.slice(0,10)));
  $("time-tomorrow").setAttribute("aria-pressed",String(timeDay.value===tomorrow));
  $("time-tomorrow").disabled=tomorrow>timeDay.max;
  $("time-minus").disabled=!draft || addWallMinutes(draft,-15)<$("arrival").min;
  $("time-plus").disabled=!draft || addWallMinutes(draft,15)>$("arrival").max;
  const duration=+$("time-duration").value;
  if (draft) updateWeek(now,draft.slice(0,10));
  const inRange=draft && addWallMinutes(draft,duration-1)<=$("arrival").max;
  $("time-apply").disabled=!inRange;
  $("time-preview").textContent=inRange ?
    dayText(draft.slice(0,10),{weekday:"short",month:"short",day:"numeric"})+" · "+
    timeRange(draft,addWallMinutes(draft,duration)) : "Choose a stay within 2026 or 2027.";
  compareDraft(inRange?draft:"",duration);
}
function setDraft(value) {
  const h=Number(value.slice(11,13));
  timeDay.value=value.slice(0,10);
  timeHour.value=String(h%12 || 12);
  timeMinute.value=String(Number(value.slice(14,16)));
  setPeriod(h>=12);
  previewTime();
}
function editTime(compare=false) {
  weekStart="";
  compareContext=compare && data && lastInput ? {row:selected(),base:data,input:lastInput,match:false} : null;
  $("time-title").textContent=compareContext?"Compare arrival times":"Arrival in Vancouver";
  $("time-apply").textContent="Update prices";
  $("time-duration").value=$("duration").value;
  setDraft($("arrival").value || vancouverNow());
  $("time-dialog").showModal();
  $("time-dialog").scrollTop=0;
}
$("open-time").onclick=$("mobile-arrival").onclick=()=>editTime();
$("time-dialog").addEventListener("close",()=>{
  if (!$("time-dialog").open) {stopQuote();compareContext=null;}
});
$("time-now").onclick=()=>setDraft(vancouverNow());
$("time-ten").onclick=()=>setDraft((timeDay.value || vancouverNow().slice(0,10))+"T22:00");
$("time-today").onclick=()=>{timeDay.value=vancouverNow().slice(0,10);previewTime();};
$("time-tomorrow").onclick=()=>{timeDay.value=addWallMinutes(vancouverNow(),1440).slice(0,10);previewTime();};
$("time-plus").onclick=()=>setDraft(addWallMinutes(timeDraft(),15));
$("time-minus").onclick=()=>setDraft(addWallMinutes(timeDraft(),-15));
$("time-am").onclick=()=>{setPeriod(false);previewTime();};
$("time-pm").onclick=()=>{setPeriod(true);previewTime();};
$("time-form").oninput=$("time-form").onchange=previewTime;
$("time-cancel").onclick=()=>$("time-dialog").close();
$("time-form").onsubmit=e=>{
  e.preventDefault();
  const value=timeDraft(), duration=$("time-duration").value;
  if (!value || $("time-apply").disabled) return;
  const comparison=compareContext;
  stopQuote();
  $("time-dialog").close();
  if ($("arrival").value===value && $("duration").value===duration && data) return;
  if (comparison && comparison.base===data) {
    tryArrival(value,comparison.match?comparison.row.id:"",Number(duration));
    return;
  }
  $("arrival").value=value;
  $("duration").value=duration;
  search();
};
