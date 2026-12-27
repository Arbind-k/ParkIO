"use strict";
const $ = id => document.getElementById(id);
const address = $("address"), list = $("list"), cards = $("cards");
const statusLine = $("status"), suggestions = $("suggestions");
const notes = $("notes"), tips = $("tips"), timing = $("timing");
let data = null, active = 0, expanded = -1, showDrive = false;
let where = { address: "Rogers Arena" }, chosenLabel = where.address;
let searchNumber = 0, suggestNumber = 0, debounce, controller;
const options = () => data?.options || [];
const selected = () => options()[active];
const money = n => Number.isFinite(n) ? "$" + n.toFixed(2) : "Check price";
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
const make = (tag, text, cls) => {
  const node = document.createElement(tag);
  if (text !== undefined) node.textContent = text;
  if (cls) node.className = cls;
  return node;
};
function line(parent, label, value) {
  if (!value) return;
  const p = make("p");
  if (label) p.append(make("b", label + " "));
  p.append(document.createTextNode(value));
  parent.append(p);
}
function links(parent, ...items) {
  const group = make("div", undefined, "links");
  for (const [label, url] of items) {
    if (!url || !/^https?:\/\//i.test(url)) continue;
    const a = make("a", label);
    a.href = url;
    a.target = "_blank";
    a.rel = "noopener noreferrer";
    group.append(a);
  }
  if (group.childElementCount) parent.append(group);
}
async function request(path, body, signal) {
  const response = await fetch(path, body ? {
    method: "POST", headers: {"Content-Type": "application/json"},
    body: JSON.stringify(body), signal,
  } : {signal});
  const result = await response.json();
  if (!response.ok) throw Object.assign(new Error(result.error || "Search unavailable."), {
    choices: result.suggestions,
  });
  return result;
}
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
function rateButton(label, arrival, focus="") {
  const btn = make("button", label, "try");
  btn.type = "button";
  btn.onclick = () => {
    $("arrival").value = arrival;
    search(0,focus);
  };
  return btn;
}
function walkLabel(r) {
  const w = r.walk;
  if (w?.distance_km == null) return "Walk unavailable";
  if (w.minutes === 0) return "At destination";
  return w.minutes + " min walk · " + (w.metres == null ? km(w.distance_km) : distanceLabel(w.metres));
}
function details(r, index) {
  const d = make("div", undefined, "extra");
  d.id = "detail-" + index;
  const info = r.details;
  const meter = r.kind === "street_meter";
  if (!meter && r.name && short(r.address).toLowerCase() !== r.name.toLowerCase()) {
    const name = r.name.split(" · ")[0];
    if (!name.includes(short(r.address))) line(d, "", name);
  }
  if (r.operator && !meter && !r.name?.includes(r.operator)) line(d, "Operator", r.operator);
  if (meter && info.nearby_address) line(d, "Near", short(info.nearby_address));
  if (r.payment_zone || r.side || r.lot_number) {
    const lot = r.lot_number && !r.station_id ? "Lot " + r.lot_number : "";
    const zone = r.payment_zone ? "Zone " + r.payment_zone : "";
    line(d, "", [lot, zone, r.side && r.side + " side"].filter(Boolean).join(" · "));
  }
  if (!meter) {
    line(d, "Entrance", info.entrance);
    line(d, "Access", info.hours);
  }
  line(d, "Address", r.address);
  if (r.open_24h) line(d,"Access","Listed 24/7");
  if (r.private_site) line(d,"Site","Public parking listed at a privately held property. Ownership of individual spaces is unconfirmed.");
  if (r.clearance_m) line(d,"Posted clearance",r.clearance_m+" m · check your entrance");
  else if (!meter) line(d,"Clearance","Check vehicle height on site");
  if (r.credit_card) line(d,"Payment","Credit card listed at meter");
  line(d,"Conditions",info.conditions);
  if (info.charges?.length) {
    d.append(make("h3","Estimated charges"));
    for (const part of info.charges) {
      const p = make("div", undefined, "charge");
      let label = timeRange(part.from, part.until);
      if (part.hourly_cad) label += " · " + money(part.hourly_cad) + "/h";
      else if (part.amount_cad === 0 && part.hourly_cad === 0) label += " · No meter fee";
      else if (part.description === "Flat fee") label += " · Flat fee";
      p.append(make("span", label), make("b", money(part.amount_cad)));
      d.append(p);
      if (part.limit_minutes) line(d,"Posted band limit",part.limit_minutes+" min");
      if (part.description && !part.hourly_cad) line(d,"",part.description);
      if (part.billed_minutes && part.billed_minutes!==part.stay_minutes)
        line(d,"",part.stay_minutes+" min parked · "+part.billed_minutes+" min billed");
    }
    const total=make("div",undefined,"charge sum");
    total.append(make("b","Estimated total · CAD"), make("b", money(r.estimated_total_cad)+(r.tax_extra?" + tax":"")));
    d.append(total);
  }
  if (r.status === "waived") line(d, "", "No meter fee for this stay. Check the posted parking limits.");
  if (r.status === "confirm") line(d, "", info.reason);
  if (r.status === "paid" && info.rate_note) line(d, "", info.rate_note);
  if (r.event_sensitive || info.event_rates)
    line(d, "Event rates", eventRate(info.event_rates) || "May replace the regular price.");
  for (const event of info.events || []) eventLine(d,event);
  for (const text of info.warnings || []) if(text!==info.reason) line(d,"",text);
  if (info.approach_street) line(d,"Road approach",info.approach_street+" · "+distanceLabel(info.gap_m)+" estimated gap");
  line(d,"Source",r.operator+" · "+r.verification);
  line(d,"Source checked",r.source_checked_on+" · "+(r.last_verified_date?"verified "+r.last_verified_date:"no individual verification date"));
  line(d,"","Snapshot only. Verify the posted rate, fees and signs.");
  if (r.alternatives?.length) d.append(priceChart(r));
  if (r.later) {
    const when = clock(r.later.arrive_at)+(r.later.arrival.slice(0,10)!==data.arrival.slice(0,10)?" next day":"");
    const price = r.later.estimated_total_cad ? money(r.later.estimated_total_cad) + " total" : "no meter fee where permitted";
    const delay = r.later.wait_minutes <= 60 ? " (wait " + r.later.wait_minutes + " min)" : "";
    d.append(rateButton("Arrive at " + when + delay + " for " + price,
      r.later.arrival, r.id));
  }
  line(d, "From pin", distanceLabel(r.drive_m)+" mapped drive · "+distanceLabel(r.straight_line_m)+" straight line");
  if (r.driver_m!=null) line(d,"From your location",distanceLabel(r.driver_m)+" mapped drive");
  line(d, "To " + short(data.destination.label), walkLabel(r));
  links(d, ["Walking directions", r.walk.directions_url], ["Parking pin", r.map_url], ["Rates", r.source_url]);
  const tools=make("div",undefined,"actions");
  tools.append(action("Favourite",()=>savePlace(r)),action("Report",()=>reportForm(r)));
  d.append(tools);
  return d;
}
function rowItem(r, i) {
  const item = make("article", undefined, "spot " + r.status);
  const btn = make("button", undefined, "select");
  const title = shortAddress(r);
  const location = make("span", undefined, "location");
  const meta = make("span", undefined, "meta");
  const kind = r.status === "waived" ? "No meter fee" : r.kind === "street_meter" ? "Meter"
    : r.station_id ? "Park station" : r.parking_type==="parkade"?"Parkade":"Lot";
  meta.append(make("span", walkLabel(r), "walk"));
  if (data.sort === "drive") meta.append(make("span", km(r.driving_km) + " drive"));
  else if (!r.walk.path) meta.append(make("span", km(r.distance_km) + " away"));
  meta.append(make("span", kind));
  if (r.badges.length) {
    const tags=make("span",undefined,"badges");
    for (const label of r.badges) tags.append(make("span",label));
    location.append(tags);
  }
  location.append(make("strong", title), meta);
  if (r.comparison?.explanation) location.append(make("span",r.comparison.explanation,"saving"));
  if (r.event_sensitive || r.needs_check || r.status==="confirm") {
    const warning=r.status==="confirm"?"Confirm price before parking":r.needs_check?"Check access or fees":"Regular rate · check events";
    location.append(make("span",warning,"caution"));
  }
  if (r.discount) {
    const saved = r.savings_cad > 0 ? " · Save " + money(r.savings_cad) : "";
    const label = r.discount.includes(",") ? "Price caps applied" : r.discount;
    location.append(make("span", label + saved, "saving"));
  }
  const price = make("span", money(r.estimated_total_cad), "price");
  if (r.tax_extra && r.status === "paid") price.append(make("small", "+ tax", "extra-charge"));
  if (r.status!=="confirm" && !r.tax_extra) price.append(make("small","total","extra-charge"));
  btn.append(make("span", String(data.offset + i + 1), "rank"), location, price);
  btn.onclick = () => selectRow(i);
  const toggle = make("button", undefined, "expand");
  toggle.type = "button";
  toggle.setAttribute("aria-label", "Details for " + title);
  toggle.setAttribute("aria-controls", "detail-" + i);
  toggle.onclick = () => selectRow(i, true);
  const more = details(r, i);
  more.hidden = true;
  const commands=make("div",undefined,"row-actions");
  const detailButton=action("Details",()=>selectRow(i,true));
  detailButton.setAttribute("aria-controls",more.id);
  commands.append(action("Directions",()=>directions(r),"primary"),detailButton,action("Park here",()=>beginParking(r)));
  item.append(btn, toggle, commands, more);
  return item;
}
function otherNotes() {
  for (const t of data.tips || []) {
    const article = make("article", undefined, t.type);
    const tag = t.type === "offer" ? "Customer offer" : t.type === "event" ? "Event rate" : "Community tip · Verify";
    const top = make("div", undefined, "quick");
    top.append(make("span", tag), make("span", km(t.distance_km) + (data.sort === "drive" ? " drive" : data.sort === "walk" ? " walk" : " away")));
    article.append(top, make("h3", shortAddress(t)));
    if (t.type === "offer") {
      const limit = t.limit_minutes ? " · " + t.limit_minutes + " min max" : "";
      line(article, "No fee for", t.eligibility + limit);
      line(article, "", t.conditions);
      const times = [t.days && !["daily", "unspecified"].includes(t.days) ? t.days : "",
        t.from && "from " + clock(t.from), t.until && "until " + clock(t.until),
        t.valid_through && "through " + t.valid_through].filter(Boolean);
      line(article, "", times.join(" · "));
    } else if (t.type === "event") {
      line(article, "", eventRate(t.rates));
      line(article, "", "Confirm the price for your event.");
    } else {
      // Keep the correction prominent. Unverified reports never become quotes.
      line(article, "", t.review);
      if (t.reported_terms) {
        const more = make("details");
        more.append(make("summary", "Reported terms"), make("p", t.reported_terms));
        article.append(more);
      }
    }
    if(t.source_checked_on)line(article,"Source checked",t.source_checked_on+" · terms unconfirmed");
    links(article, ["Map", t.map_url], ["Source", t.source_url], ["Cross-check", t.cross_check]);
    notes.append(article);
  }
}
function cheaperBy(t) {
  const current = selected(), q = t.quote;
  if (!q || current?.status !== "paid" || current.location_id === q.location_id ||
      current.needs_check || Boolean(current.tax_extra) !== q.tax_extra) return 0;
  return Math.max(0, Math.round((current.estimated_total_cad - q.total_cad) * 100) / 100);
}
function compareTip() {
  if (!notes.hidden || tips.hidden) return;
  const best = Math.max(0, ...(data.reddit || []).map(cheaperBy));
  tips.textContent = "Community Tips";
  if (best > 0) {
    tips.textContent = "Community Tips";
    if (!mobile()) tips.append(make("span", "≈" + money(best) + " less", "difference"));
    tips.title = "Estimated savings on regular rates compared with option " + (data.offset+active+1);
  } else tips.removeAttribute("title");
}

function redditNotes() {
  notes.append(make("p", "Saved Reddit posts. Estimates use ParkIO’s rates for your stay. Check signs and event prices.", "report-intro"));
  const rows = [...data.reddit].sort((a,b) => cheaperBy(b) - cheaperBy(a));
  for (const t of rows) {
    const article = make("article", undefined, "reddit");
    const top = make("div", undefined, "quick");
    const tag = t.topic === "reddit_offer_unconfirmed" ? "Shopper tip · Unverified"
      : t.topic === "reddit_curb_report" ? "Street tip · Check signs"
      : t.offers?.length ? "Free if eligible" : "Reddit tip";
    top.append(make("span", tag, t.offers?.length ? "eligible" : ""), make("span", walkLabel(t)));
    const address = shortAddress(t);
    const title = t.name.includes("·") ? t.name.split("·")[0].trim() + " · " + address : address;
    article.append(top, make("h3", title));
    const q = t.quote;
    if (q) {
      const saving = cheaperBy(t);
      const p = make("p", undefined, "tip-price");
      p.append(make("b", money(q.total_cad) + (q.tax_extra ? " + tax" : "") + (q.event_sensitive ? " regular" : " total")));
      if (saving) p.append(make("span", "Est. " + money(saving) + " less than #" + (data.offset+active+1), "saving"));
      else if (selected()?.location_id === q.location_id) p.append(make("span", "Selected · #" + (data.offset+active+1)));
      article.append(p);
    }
    if (t.offers?.length) {
      const offer = t.offers[0];
      const limit = offer.limit_minutes ? " · " + offer.limit_minutes + " min max" : "";
      line(article, "No fee for", offer.eligibility + limit);
      line(article, "", offer.conditions);
      const more = make("details");
      more.append(make("summary", "Reddit report & other terms"));
      for (const item of t.offers.slice(1)) line(more, "For " + item.eligibility, item.conditions);
      line(more, "Reported", t.reported_terms);
      line(more, "Check", t.review);
      article.append(more);
    } else if (t.topic === "reddit_offer_unconfirmed" || t.topic === "reddit_curb_report") {
      line(article, "Reported", t.reported_terms);
      line(article, "", t.review);
    } else {
      // Corrections and eligibility take priority over old prices in a post.
      if (data.event_parking && !q) {
        line(article, "", "Check the event rate. Regular prices and offers may change.");
      } else line(article, "", t.review);
      if (t.reported_terms) {
        const more = make("details");
        more.append(make("summary", "What people reported"), make("p", t.reported_terms));
        if (data.event_parking && !q) line(more, "Regular terms", t.review);
        article.append(more);
      }
    }
    if(t.source_checked_on)line(article,"Source checked",t.source_checked_on+" · community report");
    links(article, ["Reddit post", t.source_url], ["Check terms", t.cross_check || q?.source_url],
      ["Walking directions", t.walk.directions_url]);
    const number = q ? options().findIndex(r => r.location_id === q.location_id) : -1;
    if (number >= 0 && number !== active) {
      const go = make("button", "View #" + (data.offset+number + 1), "view-spot");
      go.type = "button";
      go.onclick = () => {
        setPanel(false);
        showDrive = false;
        selectRow(number, false, true);
        cards.children[number].querySelector(".select").focus({preventScroll: true});
        if (window.innerWidth <= 760) canvas.scrollIntoView({block: "center"});
      };
      article.querySelector(".tip-price")?.append(go);
    }
    notes.append(article);
  }
}
function showNotes(reddit = !!data.reddit?.length) {
  notes.textContent = "";
  if (data.reddit?.length && data.tips?.length) {
    const tabs = make("div", undefined, "tip-switch");
    for (const [label, first] of [["Community Tips", true], ["Offers & more", false]]) {
      const b = make("button", label);
      b.type = "button";
      b.setAttribute("aria-pressed", String(reddit === first));
      b.onclick = () => {
        showNotes(first);
        notes.querySelector('[aria-pressed="true"]').focus({preventScroll:true});
      };
      tabs.append(b);
    }
    notes.append(tabs);
  }
  if (reddit) redditNotes();
  else otherNotes();
  list.scrollTop = 0;
}
function setPanel(open) {
  tips.setAttribute("aria-expanded", String(open));
  const label = "Community Tips";
  tips.textContent = open ? "Back to parking" : label;
  tips.removeAttribute("title");
  $("pager").hidden=open||data.total<=options().length;
  $("picks").hidden=$("context").hidden=open;
  cards.hidden = open;
  notes.hidden = !open;
  timing.hidden = open || !timing.childElementCount;
  $("fine").hidden = open || !options().length;
  statusLine.hidden = open;
  $("stats").textContent = "";
  const heading = open ? (selected() ? "Compare with #" + (data.offset+active+1) : label)
    : data.total ? (data.offset+1)+"–"+(data.offset+options().length)+" of "+data.total : "0 matches";
  $("stats").append(make("b", heading));
  if (!open && !mobile()) $("stats").append(document.createTextNode(timeRange(data.arrival, data.departure)));
  if (open) showNotes();
  $("summary").textContent=heading;
  compareTip();
  list.scrollTop = 0;
}
tips.onclick = () => { if (data) setPanel(notes.hidden); };
function showTiming() {
  timing.hidden = true;
  timing.textContent = "";
  const wait = data.free_later;
  if (wait) {
    const timingAt = wait.arrival.slice(11, 16);
    timing.append(make("span", "Arrive " + wait.wait_minutes + " min later for no meter fee."),
      rateButton("Try " + clock(timingAt), wait.arrival));
  } else {
    // Show a shared price change once, not beneath every meter.
    const changes = new Map();
    for (const [index, r] of options().entries()) {
      if (!r.later || r.later.arrival.slice(0,10)!==data.arrival.slice(0,10)) continue;
      const t = r.later.arrive_at;
      if (!changes.has(t)) changes.set(t, []);
      changes.get(t).push({...r.later, number: data.offset+index + 1});
    }
    for (const t of [...changes.keys()].sort()) {
      const group = changes.get(t);
      if (group[0].wait_minutes > 360) continue;
      const saving = Math.max(...group.map(v => v.savings_cad));
      const text = group.length === 1
        ? "Save " + money(saving) + " on option " + group[0].number + " by arriving later."
        : "Save up to " + money(saving) + " on " + group.length + " options.";
      timing.append(make("span", text), rateButton("Try " + clock(t), data.arrival.slice(0, 11) + t));
      break;
    }
  }
  timing.hidden = !timing.childElementCount;
}
function selectRow(index, toggle = false, fromMap = false) {
  if (fromMap && !notes.hidden) setPanel(false);
  active = index;
  expanded = fromMap || (toggle && index !== expanded) ? index : -1;
  if (fromMap && mobile() && !sheetLevel()) sheet(1);
  if (fromMap && document.body.classList.contains("collapsed")) $("collapse").click();
  [...cards.children].forEach((el, i) => {
    el.classList.toggle("active", i === active);
    el.querySelector(".select").setAttribute("aria-pressed", String(i === active));
    el.querySelector(".expand").setAttribute("aria-expanded", String(i === expanded));
    el.querySelector(".extra").hidden = i !== expanded;
    el.querySelector(".row-actions .link").textContent=i===expanded?"Less":"Details";
    el.querySelector(".row-actions .link").setAttribute("aria-expanded",String(i===expanded));
  });
  const row = cards.children[index];
  if ((toggle || fromMap) && row) {
    const box = list.getBoundingClientRect(), rect = row.getBoundingClientRect();
    if (rect.top < box.top) list.scrollTop += rect.top - box.top;
    else if (rect.bottom > box.bottom) list.scrollTop += Math.min(rect.bottom - box.bottom, rect.top - box.top);
  }
  updateRoute();
  compareTip();
  if (fromMap || manualView && !toggle) redraw(); else fit();
}
function updateRoute() {
  const r = selected();
  $("route").hidden = !r;
  if (!r) return;
  $("map-address").textContent = shortAddress(r);
  const distance = showDrive ? (r.driver_m!=null?distanceLabel(r.driver_m)+" from your location":distanceLabel(r.drive_m)+" drive from pin") : walkLabel(r);
  $("map-distance").textContent = distance + " · " + money(r.estimated_total_cad);
  $("directions").href = r.walk.directions_url;
  $("directions").setAttribute("aria-label", "Walking directions from " + shortAddress(r) + " to " + data.destination.label);
  $("route-toggle").disabled = !r.road_path?.length;
  $("route-toggle").textContent = showDrive ? (r.walk.path ? "Walk" : "Hide drive") : "Drive";
  $("route-toggle").setAttribute("aria-pressed", String(showDrive));
}
$("route-toggle").onclick = () => { showDrive = !showDrive; updateRoute(); fit(); };
function render(focus) {
  active = 0;
  expanded = -1;
  showDrive = data.sort === "drive";
  tips.hidden = !data.tips?.length && !data.reddit?.length;
  $("bar").hidden = !options().length && tips.hidden;
  statusLine.textContent = options().length ? "" : (filters.budget===0 ? "No supported $0 stays. " : "No matching parking. ") +
    "Increase your budget, walk limit or radius. Try another arrival time or clear filters.";
  if (!options().length && Object.keys(filters).length) statusLine.append(action("Clear all",()=>{filters={}; chips(); search();}));
  plannerContext();
  showTiming();
  cards.textContent = "";
  cards.append(...options().map(rowItem));
  const waived = options().some(r => r.status === "waived");
  const uncertain = options().some(r => r.status === "confirm");
  $("fine").textContent = "Walks are approximate. " + (waived ? "No meter fee only where parking is permitted. Check the signs."
    : uncertain ? "Prices need confirmation. These locations are ordered by distance."
    : "Estimated totals in CAD. Check signs and event rates. No live availability.");
  if (!data.reddit?.length) {
    const place = data.destination.source === "landmark" ? data.destination.label : "downtown Vancouver";
    const a = make("a", "Search Reddit for parking tips");
    a.href = "https://www.reddit.com/r/askvan/search/?" + new URLSearchParams({
      q: "cheap free parking " + place, restrict_sr: "on", sort: "relevance",
    });
    a.target = "_blank";
    a.rel = "noopener noreferrer";
    $("fine").append(" ", a);
  }
  $("elapsed").textContent = "Calculated in " + data.calculation_ms.toFixed(2) + " ms.";
  $("elapsed").hidden = false;
  setPanel(false);
  const match=options().findIndex(o=>o.id===focus);
  selectRow(Math.max(0,match));
  if (match>0) list.scrollTop=cards.children[match].offsetTop;
  if (focus && match<0) message("That parking option is no longer in this search. Showing current matches.");
}

function closeSuggestions() {
  ++suggestNumber;
  clearTimeout(debounce);
  suggestions.hidden = true;
}
function choices(items) {
  suggestions.textContent = "";
  for (const item of items || []) {
    const duplicate = items.some(o => o !== item && o.label === item.label);
    const btn = make("button", item.label);
    btn.type = "button";
    if (duplicate) btn.append(make("small", item.source + " · " +
      item.latitude.toFixed(5) + ", " + item.longitude.toFixed(5)));
    btn.onclick = () => {
      privatePin=false; userSearched=true;
      const asPin = item.pin || duplicate || item.label.includes(" · ");
      where = asPin ? {latitude: item.latitude, longitude: item.longitude} : {address: item.label};
      address.value = chosenLabel = item.label;
      search();
    };
    suggestions.append(btn);
  }
  suggestions.hidden = !suggestions.childElementCount;
}
function quickPicks() {
  const places=recentPlaces();
  choices([...places, ...["Rogers Arena","BC Place","Canada Place","Orpheum Theatre","Queen Elizabeth Theatre"]
    .filter(label=>!places.some(p=>p.label===label)).map(label=>({label}))].slice(0,7));
}
function clearResults() {
  data = null;
  $("picks").replaceChildren(); $("context").replaceChildren(); $("pager").hidden=true;
  cards.textContent = "";
  notes.textContent = "";
  $("bar").hidden = timing.hidden = $("route").hidden = true;
  $("elapsed").hidden = $("fine").hidden = true;
  statusLine.hidden = false;
  statusLine.className = "";
  $("summary").textContent="";
  list.scrollTop = 0;
  redraw();
}
async function search(offset=0, focus="") {
  if (!$("filters").checkValidity()) {
    list.removeAttribute("aria-busy");
    ++searchNumber; controller?.abort(); $("go").disabled=false;
    clearResults(); statusLine.textContent="Choose a valid Vancouver arrival during 2026 or 2027.";
    if (mobile()) {$("filters").classList.add("editing");$("trip").setAttribute("aria-expanded","true");}
    $("filters").reportValidity(); return;
  }
  const current = ++searchNumber;
  controller?.abort();
  controller = new AbortController();
  closeSuggestions();
  const inputText = address.value.trim();
  if (inputText && inputText !== chosenLabel) {
    privatePin=false; where = {address: inputText};
    chosenLabel = "";
  } else if (!inputText && pin) {
    where = ll(...pin);
    chosenLabel = "";
  } else if (!inputText && !pin) {
    $("go").disabled=false;list.removeAttribute("aria-busy");
    address.focus();
    quickPicks();
    return;
  }
  const input = {
    view: "planner", ...where, offset,focus,filters,profile:preferences.profile,
    ...(preferences.profile==="custom"?{weights:preferences.weights}:{}), ...(driver?{driver}:{}),
    arrival: $("arrival").value,
    duration_minutes: Number($("duration").value), radius_km: Number($("radius").value),
    event: $("event").checked ? "event" : "unknown", sort: $("sort").value,
  };
  $("radius-label").textContent = input.sort === "drive" ? "Max drive" : input.sort === "walk" ? "Max walk" : "Radius";
  clearResults();
  statusLine.textContent = "Finding parking…";
  $("go").disabled=true; list.setAttribute("aria-busy","true"); closeTrip();
  try {
    const result = await request("/api/search", input, controller.signal);
    if (current !== searchNumber) return;
    data = result;
    const dest = data.destination;
    const nextPin=xy(dest.latitude,dest.longitude);
    if (!pin || gap(nextPin,pin)>.05 || offset || focus) manualView=false;
    pin = nextPin;
    if (inputText === address.value.trim()) {
      if (where.address) address.value = chosenLabel = dest.label;
      address.placeholder = dest.source === "pin" ? dest.label : "Venue, address or intersection";
    }
    $("mapnote").textContent = "Tap the map or drag the pin";
    $("trip").textContent=clock(data.arrival)+" · "+$("duration").selectedOptions[0].textContent+" · "+input.radius_km+" km · "+$("sort").selectedOptions[0].textContent+" ▾";
    render(focus);
    if (!privatePin && userSearched) recordRecent(dest);
    if (mobile() && sheetLevel()===0) sheet(1);
  } catch (err) {
    if (current !== searchNumber || err.name === "AbortError") return;
    if (mobile() && !sheetLevel()) sheet(1);
    clearResults();
    statusLine.className = "error";
    statusLine.textContent = err.name==="TypeError"?"Local server unreachable. Check that ParkIO is running.":err.message;
    statusLine.append(action("Retry",()=>search()));
    if (driver) statusLine.append(action("Remove driving origin",()=>{driver=null;search();}));
    $("mapnote").textContent = "Tap the map to set your destination";
    if (err.choices?.length && inputText === address.value.trim()) choices(err.choices);
  } finally {
    if (current===searchNumber) {$("go").disabled=false;list.removeAttribute("aria-busy");}
  }
}
$("filters").onsubmit = e => {e.preventDefault(); userSearched=true; search();};
for (const id of ["arrival", "duration", "radius", "event", "sort"]) $(id).onchange = () => search();
$("info").onclick = () => $("about").showModal();
$("about").onclick = e => {
  if (e.target !== $("about")) return;
  const r = e.target.getBoundingClientRect();
  if (e.clientX < r.left || e.clientX > r.right || e.clientY < r.top || e.clientY > r.bottom) e.target.close();
};
address.onfocus = () => {
  if (!address.value.trim() || address.value === chosenLabel) {
    address.select();
    quickPicks();
  }
};
address.oninput = () => {
  closeSuggestions();
  ++searchNumber; controller?.abort(); $("go").disabled=false; list.removeAttribute("aria-busy");
  if (!data) statusLine.textContent="Choose a destination to search.";
  const q = address.value.trim(), seq = suggestNumber;
  if (!q) return quickPicks();
  if (q.length < 2) return;
  debounce = setTimeout(async () => {
    try {
      const body = await request("/api/suggest?q=" + encodeURIComponent(q));
      if (seq === suggestNumber) choices(body.suggestions);
    } catch {
      if (seq === suggestNumber) {closeSuggestions();message("Suggestions unavailable. Submit an address to retry.");}
    }
  }, 140);
};
document.addEventListener("pointerdown", e => {
  if (!e.target.closest(".searchbox")) closeSuggestions();
});
document.addEventListener("focusin", e => {
  if (!e.target.closest(".searchbox")) closeSuggestions();
});
document.addEventListener("keydown", e => {
  if (suggestions.hidden) return;
  if (e.key === "Escape") {
    e.preventDefault();
    address.focus();
    closeSuggestions();
  } else if (e.key === "ArrowDown" && e.target === address) {
    e.preventDefault();
    suggestions.firstChild?.focus();
  } else if (suggestions.contains(e.target) && ["ArrowDown", "ArrowUp"].includes(e.key)) {
    e.preventDefault();
    if (e.key === "ArrowUp") (e.target.previousElementSibling || address).focus();
    else (e.target.nextElementSibling || suggestions.firstChild).focus();
  }
});
