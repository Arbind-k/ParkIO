import { shortMoney } from "./format.js";
import { placePin } from "./map.js";
import { trip } from "./state.js";
import { store } from "./storage.js";
import { $, action, address, glyph, make, message } from "./ui.js";

let search;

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
let pendingDriver, driverRequest = 0;
const distanceMode=()=>["walk","drive"].includes($("sort").value)?$("sort").value:"radius";

// Restore the previous type, meter payment filter and sort when leaving
// private lots. Preserve any changes to the stay, budget or walk limit.
let beforeLots = null;
function parkingShortcut(type) {
  const filters = {...trip.filters};
  if (filters.type === "private" && type !== "lot") {
    if (type === "private") type = beforeLots?.type;
    if (beforeLots) {
      $("sort").value = beforeLots.sort;
      if (beforeLots.card) filters.card = true;
    }
  } else if (type === "private") {
    beforeLots = {type:filters.type, card:filters.card, sort:$("sort").value};
    $("sort").value = "value";
  } else if (type === "street" && filters.type === "street") {
    type = undefined;
    delete filters.card;
  }
  if (type) filters.type = type;
  else delete filters.type;
  if (type === "private" || type === "lot") delete filters.card;
  trip.filters = filters;
  search();
}

function clearFilters() {
  trip.filters={}; trip.driver=null;
  $("radius").value="1.5"; $("event").checked=false;
  chips(); search();
}
function chips() {
  const privateLots = trip.filters.type === "private";
  if (!privateLots) beforeLots = null;
  $("private-lots").setAttribute("aria-pressed", String(privateLots));
  $("street-meters").setAttribute("aria-pressed", String(trip.filters.type === "street"));
  $("private-lots").title = privateLots ? "Return to previous parking results" :
    "Meters full? Compare private lots and parkades by Best Value";
  $("street-meters").title = trip.filters.type === "street" ? "Show all parking" : "Show street meters only";
  const group=$("applied");
  group.replaceChildren();
  function remove(label,reset) {
    const button=action(label,()=>{
      reset(); chips(); search();
      (group.querySelector("button")||$("more")).focus({preventScroll:true});
    },"chip");
    button.setAttribute("aria-label","Remove "+label);
    button.append(glyph("x"));
    group.append(button);
  }
  const labels={
    budget:trip.filters.budget===0 && !trip.filters.under?"Free parking":(trip.filters.under?"Under ":"Up to ")+shortMoney(trip.filters.budget),
    walk_minutes:trip.filters.walk_minutes+" min walk",walk_metres:trip.filters.walk_metres+" m walk",
    height_m:"Height "+trip.filters.height_m+" m",
    type:{street:"Street meters",lot:"Lots & garages",parkade:"Parkades",private:"Private lots"}[trip.filters.type],
    known_price:"Priced only",card:"Card meters",open_24h:"24/7"
  };
  // Keep a filter and its modifier (e.g. an exclusive upper bound) together.
  for (const k of Object.keys(trip.filters)) if (k!=="under") remove(labels[k],()=>{
    delete trip.filters[k];
    if (k==="budget") delete trip.filters.under;
  });
  if ($("event").checked) remove("Event parking",()=>{$("event").checked=false;});
  if ($("radius").value!=="1.5") remove(
    {radius:"Radius",drive:"Max drive",walk:"Max walk"}[distanceMode()]+" "+$("radius").value+" km",
    ()=>{$("radius").value="1.5";});
  if (trip.driver) remove("Driving origin",()=>{trip.driver=null;});
  const count=group.childElementCount;
  group.hidden=!count;
  $("more").querySelector("span").textContent="Filters"+(count?" ("+count+")":"");
  if (count) group.append(action("Clear all",clearFilters,"clear link"));
}
function presets(group,values,field,label) {
  for(const n of values) {
    const b=action(label(n),()=>{
      $(field).value=b.getAttribute("aria-pressed")==="true"?"":n;
      if (field==="budget") $("bound").value=n?"under":"max";
      syncPresets();
    },"chip");
    b.dataset.value=n;
    $(group).append(b);
  }
}
function syncPresets(){
  for(const [id,field] of [["price-presets","budget"],["walk-presets","minutes"]]){
    for(const b of $(id).children) {
      const on=$(field).value!=="" && +$(field).value===+b.dataset.value &&
        (field!=="budget" || ($("bound").value==="under")===!!+b.dataset.value);
      b.setAttribute("aria-pressed",String(on));
    }
  }
}
function walkPreference(n) {
  const short=trip.data?.value_policy?.short_walk ?? 8, long=trip.data?.value_policy?.long_walk ?? 15;
  const span=m=>[Math.floor(m)?Math.floor(m)+" min":"",m%1?Math.round(m%1*60)+" sec":""].filter(Boolean).join(" ");
  return "For each $1 saved, allow "+span(n)+" of extra walking on short trips. After "+short+
    " min, allow "+span(n/2)+" per $1. After "+long+" min, allow "+span(n/4)+" per $1.";
}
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
const updateDriver=()=>{$("driver").textContent=pendingDriver?"Remove driving origin":"Use my location as driving origin";};
function syncMeterPayment() {
  $("card").disabled = !["all", "street"].includes($("kind").value);
  if ($("card").disabled) $("card").checked = false;
}
function fillForm(f) {
  $("budget").value=f.budget??""; $("bound").value=f.under?"under":"max";
  $("minutes").value=f.walk_minutes??""; $("metres").value=f.walk_metres??"";
  $("kind").value=f.type||"all"; $("open-day").checked=!!f.open_24h;
  $("known").checked=!!f.known_price; $("card").checked=!!f.card;
  syncMeterPayment();
  $("units").value="m"; setHeight(f.height_m??null);
}
function position(done, error) {
  if (!navigator.geolocation) return error("Location unavailable. Enter a venue or drop a pin.");
  navigator.geolocation.getCurrentPosition(p=>done({latitude:p.coords.latitude,longitude:p.coords.longitude}),
    ()=>error("Location unavailable or denied. Enter a venue or drop a pin."),{timeout:9000,maximumAge:30000});
}

function describeDistance() {
  const mode=$("distance-mode").value;
  $("radius-label").textContent={drive:"Max drive",walk:"Max walk",radius:"Search radius"}[mode];
  $("basis-note").textContent={
    drive:"Uses Shortest drive. The limit starts at the destination pin and excludes dotted gaps.",
    walk:"Uses Shortest walk. The limit follows the estimated walking route.",
    radius:"Best Value, Cheapest and Closest use a straight-line radius. For a drive limit, choose Drive from pin."
  }[mode];
}

function showTolerance() {
  const n=+$("tolerance").value;
  $("tolerance-label").value=n+" min";
  $("tolerance").setAttribute("aria-valuetext",n+(n===1?" minute":" minutes")+" per dollar");
  $("tolerance-hint").textContent=walkPreference(n);
  $("use-default-walk").hidden=n===defaultPrefs.minutesPerDollar;
}

function showProfile() {
  $("weights").hidden=$("profile").value!=="custom";
  $("walk-choice").hidden=$("profile").value!=="balanced";
}

function openFilters() {
  fillForm(trip.filters);
  $("range").value=$("radius").value;
  $("event-draft").checked=$("event").checked;
  $("distance-mode").value=distanceMode();
  describeDistance();
  syncPresets();
  $("tolerance").value=preferences.minutesPerDollar; showTolerance();
  $("profile").value=preferences.profile; showProfile();
  for (const [k,v] of Object.entries(preferences.weights)) {
    const c=$("weight-"+k); c.value=v; c.oninput();
  }
  pendingDriver=trip.driver; updateDriver();
  $("advanced").showModal(); $("advanced").scrollTop=0;
}

function resetFilters() {
  fillForm({}); pendingDriver=null; driverRequest++; updateDriver();
  $("range").value="1.5";$("event-draft").checked=false;
  $("distance-mode").value="radius";describeDistance();
  $("inches").setCustomValidity("");syncPresets();
}

function applyFilters(e) {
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
  const weights = {};
  for (const key of Object.keys(defaultPrefs.weights)) {
    weights[key] = Number($("weight-" + key).value);
  }
  preferences = {profile, minutesPerDollar, weights};
  store.set("preferences",preferences);
  $("event").checked=$("event-draft").checked;
  $("radius").value=$("range").value;
  const mode=$("distance-mode").value;
  if (mode!==distanceMode()) $("sort").value=mode==="radius"?"value":mode;
  trip.filters = f;
  trip.driver = pendingDriver;
  $("advanced").close();
  chips();
  search();
}

function toggleDriver() {
  if (pendingDriver) {pendingDriver=null;updateDriver();return;}
  const n=++driverRequest;
  $("driver").textContent="Locating…";
  position(point=>{if (n===driverRequest) {pendingDriver=point;updateDriver();}},
    warning=>{if(n===driverRequest) $("driver").textContent=warning+" Retry";});
}

function locateDestination() {
  const n=trip.revision;
  position(point=>{
    if (n!==trip.revision) return;
    trip.privatePin=true; placePin(point); trip.where=point;
    trip.chosenLabel=address.value=""; search();
  },message);
}

function initFilters(onSearch) {
  search = onSearch;
  $("street-meters").onclick = () => parkingShortcut("street");
  $("private-lots").onclick = () => parkingShortcut("private");
  $("all-lots").onclick = () => parkingShortcut("lot");
  $("kind").onchange = syncMeterPayment;
  presets("price-presets",[0,5,10,20],"budget",n=>n?"Under $"+n:"Free parking");
  presets("walk-presets",[2,5,10,15,20],"minutes",n=>n+" min");
  $("distance-mode").onchange = describeDistance;
  for (const [k,name] of Object.entries({cost:"Stay cost",walk:"Walking time",drive:"Drive distance",availability:"Availability · unavailable"})) {
    const label=make("label",name), control=make("input"), output=make("output");
    control.type="range"; control.min=0; control.max=100; control.id="weight-"+k;
    control.disabled = k==="availability";
    control.oninput=()=>{output.value=control.value;};
    label.append(control,output); $("weights").append(label);
  }
  $("tolerance").oninput = showTolerance;
  $("use-default-walk").onclick=()=>{
    $("tolerance").value=defaultPrefs.minutesPerDollar;
    showTolerance();
    $("tolerance").focus();
  };
  $("profile").onchange = showProfile;
  $("units").onchange=()=>setHeight(heightValue());
  $("more").onclick = openFilters;
  $("reset").onclick = resetFilters;
  $("custom").onsubmit = applyFilters;
  $("custom").oninput=()=>{$("inches").setCustomValidity("");syncPresets();};
  $("driver").onclick = toggleDriver;
  $("advanced").onclose=()=>{driverRequest++;$("inches").setCustomValidity("");};
  $("locate").onclick = locateDestination;
  chips();
}

export { chips, clearFilters, initFilters, preferences, rankingInput, walkPreference };
