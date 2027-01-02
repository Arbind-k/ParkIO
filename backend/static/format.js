const money = n => Number.isFinite(n) ? "$" + n.toFixed(2) : "Check price";
const shortMoney = n => money(n).replace(/\.00$/,"");
const distanceLabel = m => m < 1000 ? Math.round(m) + " m" : (m / 1000).toFixed(1) + " km";
const km = n => n === 0 ? "<5 m" : distanceLabel(n*1000);
const short = label => label.replace(/, Vancouver, BC$/i, "");
const shortAddress = row => short(row.address).split(" · ").pop()
  .replace(/\bBoulevard\b/gi, "Blvd").replace(/\bStreet\b/gi, "St")
  .replace(/\bAvenue\b/gi, "Ave").replace(/\bCrescent\b/gi, "Cres");
const clock = value => {
  const [, h, m] = value.match(/(\d{2}):(\d{2})/);
  return (Number(h) % 12 || 12) + ":" + m + (Number(h) < 12 ? " AM" : " PM");
};
const timeRange = (a, b) => {
  let start = clock(a), end = clock(b);
  const next = (!a.includes("(+1 day)") && b.includes("(+1 day)")) || (a.includes("T") && b.slice(0, 10) > a.slice(0, 10));
  if (!next && start.slice(-2) === end.slice(-2)) start = start.slice(0, -3);
  return start + "–" + end + (next ? " (+1 day)" : "");
};
function eventRate(rates) {
  if (!rates?.length) return "";
  const values = rates.map(r => {
    if (r.amount_cad == null) return "Confirm with the operator";
    return money(r.amount_cad) + (r.upper_amount_cad != null ? "–" + money(r.upper_amount_cad) : "")
      + (r.minutes ? " per " + r.minutes + " min" : r.product === "event_hourly" ? "/h" : "")
      + (r.terms ? " · " + r.terms : "");
  });
  return [...new Set(values)].join(" / ");
}
function walkLabel(r) {
  const w = r.walk;
  if (w?.distance_km == null) return "Walk unavailable";
  if (w.minutes === 0) return "At destination";
  return w.minutes + " min walk · " + (w.metres == null ? km(w.distance_km) : distanceLabel(w.metres));
}
const canCompare=r=>!!r && Number.isFinite(r.estimated_total_cad) && !r.needs_check && !r.tax_extra;
let zoneOffsets=[];
function localInstant(t){
  const rule=zoneOffsets.findLast(([start])=>t>=start*1000);
  if(rule && t<Date.UTC(2028,0,3)) return {instant:t+rule[1]*1000,timeZone:"UTC"};
  return {instant:t,timeZone:"America/Vancouver"};
}
function formatInstant(t,locale,options){
  const {instant,timeZone}=localInstant(t);
  return new Intl.DateTimeFormat(locale,{...options,timeZone}).format(instant);
}
const monthKey=t=>formatInstant(t,"sv-SE",{year:"numeric",month:"2-digit"});
const stamp=t=>formatInstant(t,"en-CA",{month:"short",day:"numeric",hour:"numeric",minute:"2-digit"});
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
function external(point,mode="driving",origin=null) {
  const to=p=>[p.latitude,p.longitude].map(n=>n.toFixed(7)).join(",");
  const dest=to(point);
  const google="https://www.google.com/maps/dir/?"+new URLSearchParams({api:1,destination:dest,travelmode:mode,...(origin?{origin:to(origin)}:{})});
  const apple="https://maps.apple.com/?"+new URLSearchParams({daddr:dest,dirflg:mode==="walking"?"w":"d",...(origin?{saddr:to(origin)}:{})});
  const waze="https://www.waze.com/ul?"+new URLSearchParams({ll:dest,navigate:"yes"});
  return [["Apple Maps",apple],["Google Maps",google],...(mode==="driving"?[["Waze",waze]]:[])];
}

function setZoneOffsets(offsets) { zoneOffsets = offsets || []; }

function routeDistance(row, drive) {
  if (!drive) return walkLabel(row);
  if (row.driver_m != null) return distanceLabel(row.driver_m) + " from your location";
  return distanceLabel(row.drive_m) + " drive from pin";
}

export {
  addWallMinutes, canCompare, clock, distanceLabel, eventRate, external, km, money,
  monthKey, routeDistance, setZoneOffsets, short, shortAddress, shortMoney, stamp,
  timeRange, tripDay, vancouverNow, walkLabel,
};
