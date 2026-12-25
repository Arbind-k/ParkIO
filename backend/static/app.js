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
const km = n => n === 0 ? "<0.01 km" : n.toFixed(2) + " km";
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
  const next = b.includes("(+1 day)") || (a.includes("T") && b.slice(0, 10) > a.slice(0, 10));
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
function rateButton(label, arrival) {
  const btn = make("button", label, "try");
  btn.type = "button";
  btn.onclick = () => {
    $("arrival").value = arrival;
    search();
  };
  return btn;
}
function walkLabel(r) {
  const w = r.walk;
  if (w?.distance_km == null) return "Walk unavailable";
  if (w.minutes === 0) return "At destination";
  return (w.distance_km ? "≈" : "") + km(w.distance_km) + " walk · " + w.minutes + " min";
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
  if (info.charges?.length) {
    for (const part of info.charges) {
      const p = make("div", undefined, "charge");
      let label = timeRange(part.from, part.until);
      if (part.hourly_cad) label += " · " + money(part.hourly_cad) + "/h";
      else if (part.amount_cad === 0 && part.hourly_cad === 0) label += " · No meter fee";
      else if (part.description === "Flat fee") label += " · Flat fee";
      p.append(make("span", label), make("b", money(part.amount_cad)));
      d.append(p);
    }
  }
  if (r.status === "waived") line(d, "", "No meter fee for this stay. Check the posted parking limits.");
  if (r.status === "confirm") line(d, "", info.reason);
  if (r.status === "paid" && info.rate_note) line(d, "", info.rate_note);
  if (r.event_sensitive || info.event_rates)
    line(d, "Event rates", eventRate(info.event_rates) || "May replace the regular price.");
  line(d, "", info.access_note);
  if (r.later) {
    const when = clock(r.later.arrive_at);
    const price = r.later.estimated_total_cad ? money(r.later.estimated_total_cad) + " total" : "no meter fee where permitted";
    const delay = r.later.wait_minutes <= 60 ? " (wait " + r.later.wait_minutes + " min)" : "";
    d.append(rateButton("Arrive at " + when + delay + " for " + price,
      data.arrival.slice(0, 11) + r.later.arrive_at));
  }
  const route = data.sort === "walk" || data.sort === "drive" ? ""
    : " · " + km(r.distance_km) + " straight line";
  line(d, "From pin", km(r.driving_km) + " drive" + route);
  line(d, "To " + short(data.destination.label), walkLabel(r));
  links(d, ["Walking directions", r.walk.directions_url], ["Parking pin", r.map_url], ["Rates", r.source_url]);
  return d;
}
function rowItem(r, i) {
  const item = make("article", undefined, "spot " + r.status);
  const btn = make("button", undefined, "select");
  const title = shortAddress(r);
  const location = make("span", undefined, "location");
  const meta = make("span", undefined, "meta");
  const kind = r.status === "waived" ? "No meter fee" : r.kind === "street_meter" ? "Meter"
    : r.station_id ? "Park station" : "Lot";
  meta.append(make("span", walkLabel(r), "walk"));
  if (data.sort === "drive") meta.append(make("span", km(r.driving_km) + " drive"));
  else if (!r.walk.path) meta.append(make("span", km(r.distance_km) + " away"));
  meta.append(make("span", kind));
  location.append(make("strong", title), meta);
  if (r.discount) {
    const saved = r.savings_cad > 0 ? " · Save " + money(r.savings_cad) : "";
    const label = r.discount.includes(",") ? "Price caps applied" : r.discount;
    location.append(make("span", label + saved, "saving"));
  }
  const price = make("span", money(r.estimated_total_cad), "price");
  if (r.tax_extra && r.status === "paid") price.append(make("small", "+ tax", "extra-charge"));
  btn.append(make("span", String(i + 1), "rank"), location, price);
  btn.onclick = () => selectRow(i);
  const toggle = make("button", undefined, "expand");
  toggle.type = "button";
  toggle.setAttribute("aria-label", "Details for " + title);
  toggle.setAttribute("aria-controls", "detail-" + i);
  toggle.onclick = () => selectRow(i, true);
  const more = details(r, i);
  more.hidden = true;
  item.append(btn, toggle, more);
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
    links(article, ["Map", t.map_url], ["Source", t.source_url], ["Cross-check", t.cross_check]);
    notes.append(article);
  }
}
function cheaperBy(t) {
  const current = selected(), q = t.quote;
  if (!q || current?.status !== "paid" || current.location_id === q.location_id ||
      Boolean(current.tax_extra) !== q.tax_extra) return 0;
  return Math.max(0, Math.round((current.estimated_total_cad - q.total_cad) * 100) / 100);
}
function compareTip() {
  if (!notes.hidden || tips.hidden) return;
  const best = Math.max(0, ...(data.reddit || []).map(cheaperBy));
  tips.textContent = data.reddit?.length ? (data.tips?.length ? "Reddit & offers" : "Reddit tips") : "Tips & offers";
  if (best > 0) {
    tips.textContent = "Reddit tips";
    tips.append(make("span", "≈" + money(best) + " less", "difference"));
    tips.title = "Estimated savings on regular rates compared with option " + (active+1);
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
      if (saving) p.append(make("span", "Est. " + money(saving) + " less than #" + (active+1), "saving"));
      else if (selected()?.location_id === q.location_id) p.append(make("span", "Selected · #" + (active+1)));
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
    links(article, ["Reddit post", t.source_url], ["Check terms", t.cross_check || q?.source_url],
      ["Walking directions", t.walk.directions_url]);
    const number = q ? options().findIndex(r => r.location_id === q.location_id) : -1;
    if (number >= 0 && number !== active) {
      const go = make("button", "View #" + (number + 1), "view-spot");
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
    for (const [label, first] of [["Reddit tips", true], ["Offers & more", false]]) {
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
  const label = data.reddit?.length ? (data.tips?.length ? "Reddit & offers" : "Reddit tips") : "Tips & offers";
  tips.textContent = open ? "Back to parking" : label;
  tips.removeAttribute("title");
  cards.hidden = open;
  notes.hidden = !open;
  timing.hidden = open || !timing.childElementCount;
  $("fine").hidden = open || !options().length;
  statusLine.hidden = open;
  $("stats").textContent = "";
  const heading = open ? (selected() ? "Compare with #" + (active+1) : label)
    : options().length + (options().length === 1 ? " option" : " options");
  $("stats").append(make("b", heading));
  if (!open) $("stats").append(document.createTextNode(timeRange(data.arrival, data.departure)));
  if (open) showNotes();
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
      if (!r.later) continue;
      const t = r.later.arrive_at;
      if (!changes.has(t)) changes.set(t, []);
      changes.get(t).push({...r.later, number: index + 1});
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
  expanded = toggle && index !== expanded ? index : -1;
  [...cards.children].forEach((el, i) => {
    el.classList.toggle("active", i === active);
    el.querySelector(".select").setAttribute("aria-pressed", String(i === active));
    el.querySelector(".expand").setAttribute("aria-expanded", String(i === expanded));
    el.querySelector(".extra").hidden = i !== expanded;
  });
  const row = cards.children[index];
  if ((toggle || fromMap) && row && window.innerWidth > 760) {
    const box = list.getBoundingClientRect(), rect = row.getBoundingClientRect();
    if (rect.top < box.top) list.scrollTop += rect.top - box.top;
    else if (rect.bottom > box.bottom) list.scrollTop += Math.min(rect.bottom - box.bottom, rect.top - box.top);
  }
  updateRoute();
  compareTip();
  fit();
}
function updateRoute() {
  const r = selected();
  $("route").hidden = !r;
  if (!r) return;
  $("map-address").textContent = shortAddress(r);
  const distance = showDrive ? km(r.driving_km) + " drive from pin" : walkLabel(r);
  $("map-distance").textContent = distance + " · " + money(r.estimated_total_cad);
  $("directions").href = r.walk.directions_url;
  $("directions").setAttribute("aria-label", "Walking directions from " + shortAddress(r) + " to " + data.destination.label);
  $("route-toggle").textContent = showDrive ? (r.walk.path ? "Show walk" : "Hide drive") : "Show drive";
  $("route-toggle").setAttribute("aria-pressed", String(showDrive));
}
$("route-toggle").onclick = () => { showDrive = !showDrive; updateRoute(); fit(); };
function render() {
  active = 0;
  expanded = -1;
  showDrive = data.sort === "drive";
  tips.hidden = !data.tips?.length && !data.reddit?.length;
  $("bar").hidden = !options().length && tips.hidden;
  statusLine.textContent = options().length ? "" : "No parking found for this stay. Try a larger search area or a shorter stay.";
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
  selectRow(0);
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
      const asPin = duplicate || item.label.includes(" · ");
      where = asPin ? {latitude: item.latitude, longitude: item.longitude} : {address: item.label};
      address.value = chosenLabel = item.label;
      search();
    };
    suggestions.append(btn);
  }
  suggestions.hidden = !suggestions.childElementCount;
}
function quickPicks() {
  choices(["Rogers Arena", "BC Place", "Canada Place"].map(label => ({label})));
}
function clearResults() {
  data = null;
  cards.textContent = "";
  notes.textContent = "";
  $("bar").hidden = timing.hidden = $("route").hidden = true;
  $("elapsed").hidden = $("fine").hidden = true;
  statusLine.hidden = false;
  statusLine.className = "";
  list.scrollTop = 0;
  redraw();
}
async function search() {
  if (!$("filters").reportValidity()) return;
  const current = ++searchNumber;
  controller?.abort();
  controller = new AbortController();
  closeSuggestions();
  const inputText = address.value.trim();
  if (inputText && inputText !== chosenLabel) {
    where = {address: inputText};
    chosenLabel = "";
  } else if (!inputText && pin) {
    where = ll(...pin);
    chosenLabel = "";
  } else if (!inputText && !pin) {
    address.focus();
    quickPicks();
    return;
  }
  const input = {
    view: "compact", ...where, arrival: $("arrival").value,
    duration_minutes: Number($("duration").value), radius_km: Number($("radius").value),
    event: $("event").checked ? "event" : "unknown", sort: $("sort").value,
  };
  $("radius-label").textContent = input.sort === "drive" ? "Max drive" : input.sort === "walk" ? "Max walk" : "Radius";
  clearResults();
  statusLine.textContent = "Finding parking…";
  try {
    const result = await request("/api/search", input, controller.signal);
    if (current !== searchNumber) return;
    data = result;
    const dest = data.destination;
    pin = xy(dest.latitude, dest.longitude);
    if (inputText === address.value.trim()) {
      if (where.address) address.value = chosenLabel = dest.label;
      address.placeholder = dest.source === "pin" ? dest.label : "Venue, address or intersection";
    }
    $("mapnote").textContent = "Tap the map or drag the pin";
    render();
  } catch (err) {
    if (current !== searchNumber || err.name === "AbortError") return;
    clearResults();
    statusLine.className = "error";
    statusLine.textContent = err.message;
    $("mapnote").textContent = "Tap the map to set your destination";
    if (err.choices?.length && inputText === address.value.trim()) choices(err.choices);
  }
}
$("filters").onsubmit = e => {e.preventDefault(); search();};
for (const id of ["arrival", "duration", "radius", "event", "sort"]) $(id).onchange = search;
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
  const q = address.value.trim(), seq = suggestNumber;
  if (!q) return quickPicks();
  if (q.length < 2) return;
  debounce = setTimeout(async () => {
    try {
      const body = await request("/api/suggest?q=" + encodeURIComponent(q));
      if (seq === suggestNumber) choices(body.suggestions);
    } catch {
      if (seq === suggestNumber) closeSuggestions();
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
// Local map uses the same projection as tools/build_city.py. All routing is server-side.
const canvas = $("map"),
  ctx = canvas.getContext("2d");
const xy = (lat, lon) => [(lon + 123.16) * 72740, (49.316 - lat) * 111220];
const ll = (x, y) => ({
  latitude: 49.316 - y / 111220,
  longitude: x / 72740 - 123.16,
});
let W = 1,
  H = 1,
  scale = 0.4,
  center = xy(49.282, -123.12),
  pin = null,
  paths,
  labels,
  markers = [],
  scheduled = false;
const screen = ([x, y]) => [
  W / 2 + (x - center[0]) * scale,
  H / 2 + (y - center[1]) * scale,
];
const world = ([x, y]) => [
  center[0] + (x - W / 2) / scale,
  center[1] + (y - H / 2) / scale,
];
const point = (event) => {
  const r = canvas.getBoundingClientRect();
  return [event.clientX - r.left, event.clientY - r.top];
};
const gap = (a, b) => Math.hypot(a[0] - b[0], a[1] - b[1]);
function redraw() {
  if (!scheduled) {
    scheduled = true;
    requestAnimationFrame(() => {
      scheduled = false;
      draw();
    });
  }
}
function fit() {
  if (!pin || !W || !H) { draw(); return; }
  const points = [pin, ...options().map(r => xy(r.latitude, r.longitude))];
  const path = showDrive ? selected()?.road_path : selected()?.walk?.path;
  if (path) points.push(...path.map(p => xy(...p)));
  const xs = points.map(p => p[0]), ys = points.map(p => p[1]);
  const x1 = Math.min(...xs), x2 = Math.max(...xs), y1 = Math.min(...ys), y2 = Math.max(...ys);
  const small = H < 420 || W < 495;
  const top = H < 420 ? 76 : 116, bottom = H < 420 ? 85 : 125;
  const side = small ? 51 : 110;
  scale = Math.max(.012, Math.min(1.22,
    (W - 2 * side) / Math.max(250, x2 - x1),
    (H - top - bottom) / Math.max(200, y2 - y1)));
  center = [(x1 + x2) / 2, (y1 + y2) / 2 + (bottom - top) / (2 * scale)];
  draw();
}
function mapBase() {
  ctx.fillStyle = "#b6dae5";
  ctx.fillRect(0, 0, W, H);
  if (!paths) return;
  ctx.save();
  ctx.translate(W / 2, H / 2);
  ctx.scale(scale, scale);
  ctx.translate(-center[0], -center[1]);
  ctx.lineJoin = "round";
  ctx.lineCap = "round";
  const fill = (key, c) => {
    ctx.fillStyle = c;
    ctx.fill(paths[key]);
  };
  const stroke = (key, c, w) => {
    ctx.lineWidth = w / scale;
    ctx.strokeStyle = c;
    ctx.stroke(paths[key]);
  };
  fill("land", "#f7f6f1");
  fill("blocks", "#e4e9e6");
  fill("parks", "#b1d9b5");
  const size = Math.min(1.7, Math.max(0.38, scale));
  stroke("streets", "#ffffff", 7 * size);
  stroke("paths", "#fcfcf7", 4 * size);
  stroke("major", "#d9cbae", 12 * size);
  stroke("major", "#fff7d7", 10 * size);
  ctx.restore();
  const used = [];
  ctx.textAlign = "center";
  ctx.textBaseline = "middle";
  ctx.lineJoin = "round";
  for (const [a, b, angle, label, main] of labels) {
    if (!main && scale < 0.39) continue;
    const [x, y] = screen([a, b]);
    if (
      x < 12 ||
      y < 8 ||
      x > W - 12 ||
      y > H - 10 ||
      used.some(([i, j]) => Math.abs(x - i) < 93 && Math.abs(y - j) < 52)
    )
      continue;
    used.push([x, y]);
    ctx.save();
    ctx.translate(x, y);
    ctx.rotate((angle * Math.PI) / 180);
    ctx.font = (main ? "600 11px" : "10px") + " -apple-system, Arial, 'Liberation Sans', sans-serif";
    ctx.lineWidth = 3;
    ctx.strokeStyle = main ? "#fff9e1" : "#f9fbf8";
    ctx.strokeText(label, 0, 0);
    ctx.fillStyle = main ? "#696953" : "#697873";
    ctx.fillText(label, 0, 0);
    ctx.restore();
  }
}
function linePath(pts, color, w, dash = []) {
  ctx.beginPath();
  pts.forEach((pt, i) => {
    if (i) ctx.lineTo(...pt);
    else ctx.moveTo(...pt);
  });
  ctx.setLineDash(dash);
  ctx.lineJoin = "round";
  ctx.lineCap = "round";
  ctx.lineWidth = w;
  ctx.strokeStyle = color;
  ctx.stroke();
  ctx.setLineDash([]);
}
function circle(x, y, r, fill, stroke, width = 2) {
  ctx.beginPath();
  ctx.arc(x, y, r, 0, Math.PI * 2);
  ctx.fillStyle = fill;
  ctx.fill();
  if (stroke) {
    ctx.lineWidth = width;
    ctx.strokeStyle = stroke;
    ctx.stroke();
  }
}
function roundedBox(x, y, width, height, radius, fill, stroke) {
  ctx.save();
  ctx.fillStyle = fill;
  ctx.shadowColor = "rgba(15,51,48,.2)";
  ctx.shadowBlur = 8;
  ctx.shadowOffsetY = 2;
  ctx.beginPath();
  const l = x - width/2, t = y - height/2, r = l + width, b = t + height;
  ctx.moveTo(l + radius, t);
  ctx.arcTo(r, t, r, b, radius);
  ctx.arcTo(r, b, l, b, radius);
  ctx.arcTo(l, b, l, t, radius);
  ctx.arcTo(l, t, r, t, radius);
  ctx.closePath();
  ctx.fill();
  ctx.shadowColor = "transparent";
  if (stroke) {ctx.lineWidth = 1.5; ctx.strokeStyle = stroke; ctx.stroke();}
  ctx.restore();
}
function textAt(text, x, y, style, color) {
  ctx.font = style;
  ctx.textAlign = "center";
  ctx.textBaseline = "middle";
  ctx.fillStyle = color;
  ctx.fillText(text, x, y + .5);
}
function occupied() {
  const frame = canvas.getBoundingClientRect();
  return [$("mapnote"), $("route"), document.querySelector(".zoom")].filter(n => !n.hidden)
    .map(n => n.getBoundingClientRect()).map(r => ({
      x: r.left - frame.left + r.width / 2, y: r.top - frame.top + r.height / 2, w: r.width, h: r.height,
    }));
}
function labelPosition(point, w, h, blocks) {
  // Offset crowded labels only. Stems keep the true parking pin visible.
  const [px, py] = point;
  if (px < -4 || py < -4 || px > W + 4 || py > H + 4) return null;
  let best, minimum = Infinity;
  for (let i = 0; i <= 84; i++) {
    const ring = Math.ceil(i / 12), angle = i * Math.PI / 6;
    const x = Math.min(W - w/2 - 6, Math.max(w/2 + 6, px + ring * 22 * Math.cos(angle)));
    const y = Math.min(H - h/2 - 19, Math.max(h/2 + 6, py + ring * 22 * Math.sin(angle)));
    const overlap = blocks.reduce((sum, b) =>
      sum + Math.max(0, (w+b.w)/2 + 6 - Math.abs(x-b.x)) *
            Math.max(0, (h+b.h)/2 + 6 - Math.abs(y-b.y)), 0);
    const penalty = 1000 * overlap + Math.hypot(x - px, y - py);
    if (penalty < minimum) {minimum = penalty; best = [x,y];}
    if (minimum < 1000 && i % 12 === 0 && i > 0) break;
    if (penalty === 0) break;
  }
  blocks.push({x: best[0], y: best[1], w, h});
  return best;
}
function draw() {
  mapBase();
  markers = [];
  if (!pin) return;
  const origin = screen(pin), [ox, oy] = origin;
  const r = selected();
  if (r && showDrive && r.road_path?.length) {
    const end = screen(xy(r.latitude, r.longitude));
    const track = r.road_path.map(p => screen(xy(...p)));
    linePath([origin, track[0]], "#526963", 2, [3,5]);
    linePath([track[track.length - 1], end], "#526963", 2, [3,5]);
    linePath(track, "#fff", 8);
    linePath(track, "#226bc4", 4.5);
  }
  if (r && !showDrive && r.walk?.path) {
    const parking = screen(xy(r.latitude, r.longitude));
    const route = r.walk.path.map(p => screen(xy(...p)));
    for (const gap of [[parking, route[0]], [route[route.length-1], origin]]) {
      linePath(gap, "#fff", 5);
      linePath(gap, "#147968", 3, [2, 5]);
    }
    linePath(route, "#fff", 8);
    linePath(route, "#087665", 4.5);
  }
  const small = H < 420 || W < 495;
  const font = "bold 13px -apple-system, BlinkMacSystemFont, Arial, 'Liberation Sans', sans-serif";
  const blocks = occupied();
  blocks.push({x: ox, y: oy-18, w: 39, h: 48});
  let title = data?.destination.label || "Destination";
  if (title.length > 32) title = title.slice(0,30).trimEnd() + "…";
  ctx.font = font;
  const titleWidth = Math.ceil(ctx.measureText(title).width + 24);
  // Preserve space around the destination even with several nearby meters.
  const titleX = Math.min(W - titleWidth / 2 - 8, Math.max(titleWidth / 2 + 8, ox));
  // A destination label should never cover the exact parking coordinate.
  const closeToTitle = options().some(v => {
    const [x,y] = screen(xy(v.latitude, v.longitude));
    return Math.abs(titleX - x) < titleWidth/2 + 18 && Math.abs(oy - 62 - y) < 27;
  });
  const titleY = closeToTitle ? oy + 25 : oy - 62;
  const showTitle = !small && ox > 0 && ox < W && titleY > 21 && titleY < H - 66 &&
    !blocks.some(b => Math.abs(titleX-b.x)<(titleWidth+b.w)/2 && Math.abs(titleY-b.y)<(30+b.h)/2);
  if (showTitle) blocks.push({x:titleX, y:titleY, w:titleWidth, h:30});
  const order = options().map((v,i) => i).sort((a,b) => Number(b===active) - Number(a===active));
  for (const i of order) {
    const item = options()[i], pt = screen(xy(item.latitude, item.longitude));
    const text = item.status === "confirm" ? "?" : money(item.estimated_total_cad);
    ctx.font = font;
    const w = small ? 30 : Math.ceil(ctx.measureText(text).width) + 42;
    const label = labelPosition(pt, w, small ? 30 : 34, blocks);
    if (label) markers.push({pt, label, i, w, text});
  }
  for (const {pt, label} of markers) {
    if (gap(pt, label) < 6) continue;
    linePath([pt,label], "#497b73", 1.5);
    circle(...pt, 3.5, "#087665", "white", 1.4);
  }
  for (const {label:[x,y], i, w, text} of [...markers].reverse()) {
    const on = i === active;
    const ink = "#006857", fill = on ? ink : "#fff";
    roundedBox(x, y, w, small ? 30 : 34, 17, fill, on ? "#fff" : "#b1cac5");
    if (!small) {
      circle(x-w/2+17, y, 11, on ? "#fff" : "#e4f3ef");
      textAt(text, x + 10, y, font, on ? "#fff" : "#103b35");
    }
    textAt(String(i+1), small ? x : x-w/2+17, y, font, small && on ? "#fff" : ink);
  }
  if (showTitle) {
    roundedBox(titleX, titleY, titleWidth, 30, 9, "#fff");
    textAt(title, titleX, titleY, font, "#263e3b");
  }
  ctx.save();
  ctx.translate(ox, oy);
  ctx.beginPath();
  ctx.moveTo(0, 0);
  ctx.bezierCurveTo(-3, -7, -16, -16, -16, -26);
  ctx.arc(0, -26, 16, Math.PI, 2 * Math.PI);
  ctx.bezierCurveTo(16, -16, 3, -7, 0, 0);
  ctx.fillStyle = "#ed593a";
  ctx.fill();
  ctx.strokeStyle = "#fff";
  ctx.lineWidth = 2.5;
  ctx.stroke();
  circle(0, -26, 6, "#fff");
  ctx.restore();
}
function zoomBy(factor, p = [W / 2, H / 2]) {
  const before = world(p);
  scale = Math.min(5, Math.max(0.012, scale * factor));
  const after = world(p);
  center = center.map((c, i) => c + before[i] - after[i]);
  redraw();
}
$("plus").onclick = () => zoomBy(1.5);
$("minus").onclick = () => zoomBy(1 / 1.5);
$("focus").onclick = fit;
canvas.onwheel = (e) => {
  e.preventDefault();
  zoomBy(Math.exp(-Math.sign(e.deltaY) * 0.22), point(e));
};
let gesture;
canvas.onpointerdown = (e) => {
  if (gesture || !e.isPrimary || e.button !== 0 || !paths) return;
  canvas.setPointerCapture(e.pointerId);
  const p = point(e),
    base = pin && screen(pin);
  const drag = base && gap([base[0], base[1] - 18], p) < 27;
  gesture = {
    id: e.pointerId,
    drag,
    p,
    center,
    base,
    original: pin,
    moved: false,
  };
};
canvas.onpointermove = (e) => {
  const g = gesture;
  if (!g || g.id !== e.pointerId) return;
  const p = point(e);
  if (!g.moved && gap(g.p, p) < 5) return;
  g.moved = true;
  if (g.drag) pin = world(g.base.map((v, i) => v + p[i] - g.p[i]));
  else center = g.center.map((v, i) => v - (p[i] - g.p[i]) / scale);
  redraw();
};
canvas.onpointercancel = (e) => {
  if (gesture?.id === e.pointerId) {
    pin = gesture.original;
    gesture = null;
    draw();
  }
};
canvas.onpointerup = (e) => {
  const g = gesture;
  if (!g || g.id !== e.pointerId) return;
  gesture = null;
  if (!g.moved) {
    if (g.drag) return;
    const marker = markers.find(m => Math.abs(m.label[0]-g.p[0]) <= m.w/2 && Math.abs(m.label[1]-g.p[1]) <= 18);
    if (marker) {
      selectRow(marker.i, false, true);
      return;
    }
    pin = world(g.p);
  } else if (!g.drag) return;
  where = ll(...pin);
  chosenLabel = "";
  address.value = "";
  address.placeholder = "Dropped pin";
  search();
};
new ResizeObserver(() => {
  W = canvas.clientWidth;
  H = canvas.clientHeight;
  const dpr = window.devicePixelRatio || 1;
  canvas.width = Math.round(W * dpr);
  canvas.height = Math.round(H * dpr);
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  fit();
}).observe(canvas);
async function start() {
  try {
    const [meta, map] = await Promise.all([request("/api/health"), request("/api/map")]);
    $("arrival").value = meta.default_arrival;
    $("snapshot").textContent = "Local parking rates checked " + meta.data_date + ".";
    paths = Object.fromEntries(Object.entries(map.paths).map(([k,v]) => [k, new Path2D(v)]));
    labels = map.labels;
    draw();
    address.value = where.address;
    await search();
  } catch (err) {
    statusLine.textContent = "Could not load ParkIO. " + err.message;
  }
}
start();
