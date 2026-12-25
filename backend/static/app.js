"use strict";
const $ = (id) => document.getElementById(id);
const money = (n) => "$" + n.toFixed(2);
const km = (r) => r.drive_m < 1 ? "<1 m" : r.driving_km.toFixed(3) + " km";
const short = (r) => r.address.replace(/, Vancouver, BC$/i, "");
const groups = {
  paid: "Paid",
  check_price: "Check price",
  no_meter_fee: "$0 meters",
  conditional_free: "Offers",
  community_tips: "Tips",
  event_rates: "Events",
};
const explanations = {
  paid: "Estimated stay in CAD · shortest mapped drive",
  check_price:
    "The minimum payment or current rate needs confirmation. Check the machine or app before parking.",
  no_meter_fee:
    "No standard meter fee for this stay. Check overnight signs and limits.",
  conditional_free:
    "Free only if you satisfy each offer’s conditions. Check the details.",
  community_tips:
    "Local and Reddit reports. Some are outdated or disputed. Check the source before parking.",
  event_rates:
    "Event prices vary. Contact the operator for your specific event.",
};
const make = (tag, text, cls) => {
  const node = document.createElement(tag);
  if (text !== undefined) node.textContent = text;
  if (cls) node.className = cls;
  return node;
};
function line(parent, label, value, cls) {
  if (!value) return;
  const p = make("p", undefined, cls);
  if (label) p.append(make("b", label + " "));
  p.append(document.createTextNode(value));
  parent.append(p);
}
function link(parent, label, url) {
  if (!url || !/^https?:\/\//i.test(url)) return;
  const a = make("a", label);
  a.href = url;
  a.rel = "noopener noreferrer";
  a.target = "_blank";
  parent.append(a);
}
async function request(path, query) {
  const response = await fetch(
    path,
    query
      ? {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(query),
        }
      : {},
  );
  const body = await response.json();
  if (!response.ok)
    throw Object.assign(new Error(body.error || "Search unavailable."), {
      choices: body.suggestions,
    });
  return body;
}
const address = $("address"),
  statusLine = $("status"),
  cards = $("cards"),
  tabs = $("tabs"),
  suggestions = $("suggestions");
let chosenLabel = "",
  data = null,
  group = "paid",
  active = 0,
  where = { address: "Rogers Arena" },
  searchNumber = 0,
  suggestNumber = 0,
  debounce;
const options = () => data?.[group] || [];
const selected = () => options()[active];
function durationLabel(n) {
  return n % 60 ? n + " min" : n / 60 + (n === 60 ? " hour" : " hours");
}
function localTime(iso) {
  // These are already Vancouver times. Do not convert to the device time zone.
  const [hour, min] = iso.slice(11, 16).split(":").map(Number);
  if (!hour && !min) return "midnight";
  return (hour % 12 || 12) + ":" + String(min).padStart(2, "0") + (hour >= 12 ? " PM" : " AM");
}
function showTiming(previous) {
  const box = $("timing"), later = data.free_later;
  if (!later && !previous) return;
  box.hidden = false;
  const action = make("button");
  action.type = "button";
  if (later) {
    box.append(make("strong", "Arrive " + later.wait_minutes + " min later for a $0 meter fee"));
    line(box, "", localTime(later.arrival) + " to " + localTime(later.departure) +
      " · " + durationLabel(data.duration_minutes), "window");
    line(box, "Nearby", later.examples.map(short).join(" · "), "places");
    action.textContent = "Show $0 meters at " + localTime(later.arrival);
    box.append(action);
    line(box, "", later.warning, "signs");
    action.onclick = () => {
      $("arrival").value = later.arrival;
      search(data.arrival);
    };
  } else {
    box.classList.add("applied");
    line(box, "Updated stay", localTime(data.arrival) + " to " + localTime(data.departure));
    action.textContent = "Back to " + localTime(previous);
    box.append(action);
    action.onclick = () => {
      $("arrival").value = previous;
      search();
    };
  }
}
function purchaseLabel(part) {
  if (!part || !(part.billed_minutes > part.stay_minutes)) return "";
  return durationLabel(part.stay_minutes) + " stay · " + durationLabel(part.billed_minutes) + " billed";
}
function describeRate(rate) {
  const value =
    rate.amount_cad === null
      ? "Quote required"
      : money(rate.amount_cad) +
        (rate.upper_amount_cad !== null
          ? "–" + money(rate.upper_amount_cad)
          : "");
  const when =
    rate.start_local || rate.end_local
      ? (rate.start_local || "?") + "–" + (rate.end_local || "?")
      : "";
  const rateLabel = rate.product.replaceAll("_", " ");
  return [
    rateLabel.slice(0, 1).toUpperCase() + rateLabel.slice(1),
    value,
    rate.minutes ? rate.minutes + " min" : "",
    rate.days === "unspecified" ? "days unconfirmed" : rate.days,
    when,
    rate.terms,
  ]
    .filter(Boolean)
    .join(" · ");
}
function details(r) {
  const d = make("div", undefined, "extra");
  const start = data.origin;
  const payment = r.meter_payment;
  if (r.access_note) line(d, "Check entrance", r.access_note, "warn");
  if (r.price_basis === "conflicting_rates") line(d, "Check rate", r.warnings[0], "warn");
  if (payment?.needs_confirmation) {
    line(d, "Payment", "Some older machines have a " +
      money(payment.older_station_minimum_cad) + " minimum. Newer ones may sell " +
      payment.newer_station_step_minutes + "-minute blocks. App rules vary.", "warn");
  }
  for (const part of r.breakdown || []) {
    const label = r.breakdown.length > 1 ? purchaseLabel(part) : "";
    line(d, part.from + "–" + part.until, [
      part.description,
      part.amount_cad === null ? "Check price" : money(part.amount_cad),
      part.limit_minutes ? part.limit_minutes + " min max" : "",
      label,
    ].filter(Boolean).join(" · "));
  }
  line(d, "Mapped drive", start.road + " to " + (r.approach_street || "access road") + ".");
  line(d, "Dotted gaps excluded", Math.round(start.snap_distance_m) + " m at the pin and " +
    Math.round(r.destination_snap_m) + " m at parking. Check both access points.", 
    start.snap_confidence === "review" || r.access_confidence === "review" ? "warn" : "");
  line(d, "Straight line", Math.round(r.straight_line_m) + " m between pins. Walking distance unavailable.");
  if (r.nearby_address)
    line(d, "Nearby address", r.nearby_address + " (approximate)");
  if (r.payment_zone && r.kind !== "street_meter")
    line(d, "Payment zone", r.payment_zone);
  if (r.eligibility) line(d, "For", r.eligibility);
  if (r.reported_terms) line(d, "Reported", r.reported_terms);
  if (r.conditions) line(d, "Conditions", r.conditions);
  if (r.review) line(d, "Check", r.review, "warn");
  if (r.entrance) line(d, r.station_id ? "Station" : "Entrance", r.entrance);
  if (r.hours) line(d, "Access", r.hours);
  if (r.limit_minutes || r.valid_through || r.from || r.until) {
    line(
      d,
      "Offer",
      [
        r.days !== "unspecified" ? r.days : "",
        r.limit_minutes ? r.limit_minutes + " min max" : "",
        r.from ? "from " + r.from : "",
        r.until ? "until " + r.until : "",
        r.valid_through ? "ends " + r.valid_through : "",
      ]
        .filter(Boolean)
        .join(" · "),
    );
  }
  if (r.schedule?.length)
    line(
      d,
      "Meter rates",
      r.schedule
        .map(
          (b) =>
            b.from +
            "–" +
            b.until +
            " " +
            money(b.hourly_cad) +
            "/h" +
            (b.limit_minutes ? " (" + b.limit_minutes + " min max)" : ""),
        )
        .join(" · ") + " · 22:00–09:00 no standard fee where permitted.",
    );
  if (r.cheaper_starts_today?.length) {
    line(
      d,
      "Same stay, lower cost",
      r.cheaper_starts_today
        .map(
          (t) =>
            t.arrive_at +
            "–" +
            t.leave_at +
            " · " +
            money(t.estimated_total_cad) +
            " (save " +
            money(t.savings_cad) +
            ")" +
            (t.price_basis === "off_hours_only" ? " where signs allow" : ""),
        )
        .join(" / "),
    );
  }
  if (r.event_rates?.length)
    for (const t of r.event_rates) line(d, "", describeRate(t), "warn");
  if (r.tariffs?.length) {
    const more = make("details");
    more.append(make("summary", "Rates & discounts for this day"));
    for (const t of r.tariffs) line(more, "", describeRate(t));
    d.append(more);
  }
  const warnings = (r.warnings || []).filter((v, i) =>
    v && v !== r.entrance && v !== r.access_note &&
    !(i === 0 && (r.price_basis === "conflicting_rates" || payment?.needs_confirmation)));
  if (warnings.length) line(d, "", warnings.join(" "), "warn");
  const links = make("p", undefined, "links");
  link(links, "Map pin ↗", r.map_url);
  link(
    links,
    r.source_url?.includes("reddit.") ? "Reddit ↗" : "Source ↗",
    r.source_url,
  );
  link(links, "Cross-check ↗", r.cross_check);
  d.append(links);
  return d;
}
function selectRow(index, focusCard = false) {
  active = index;
  const r = selected();
  Array.from(cards.children).forEach((el, i) => {
    const on = i === index;
    el.classList.toggle("active", on);
    el.firstChild.setAttribute("aria-pressed", String(on));
    el.querySelector(".extra")?.remove();
    if (on) {
      el.append(details(r));
      if (focusCard && window.innerWidth > 760)
        $("results").scrollTo({
          top: el.offsetTop - tabs.offsetHeight - 8,
          behavior: "smooth",
        });
    }
  });
  $("route").hidden = !r;
  if (r) {
    $("route").replaceChildren(
      make("b", km(r) + " drive"),
      document.createTextNode(short(r)),
    );
  }
  draw();
}
function showGroup(key) {
  group = key;
  active = 0;
  cards.replaceChildren();
  tabs.replaceChildren();
  for (const [id, name] of Object.entries(groups)) {
    if (["event_rates", "check_price"].includes(id) && !data.counts[id]) continue;
    if (id === "no_meter_fee" && data.counts.check_price && !data.counts[id]) continue;
    const btn = make("button", name);
    btn.setAttribute("aria-pressed", String(id === group));
    btn.dataset.group = id;
    btn.append(make("small", data.counts[id]));
    btn.onclick = () => {
      showGroup(id);
      fit();
    };
    tabs.append(btn);
  }
  const rows = options();
  const prefix = rows.length ? "" : "No matches for this stay in range. ";
  statusLine.textContent = prefix + explanations[key];
  if (data.origin.address_spread_m)
    line(statusLine, "Multiple address points", "Spread " + Math.round(data.origin.address_spread_m) + " m. Confirm the pin.", "warn");
  if (data.origin.snap_confidence === "review")
    line(statusLine, "Check start", Math.round(data.origin.snap_distance_m) +
      " m from pin on " + data.origin.road + ".", "warn");
  if (
    key === "paid" &&
    data.sort === "cheapest" &&
    data.best.nearest_paid &&
    (rows[0]?.location_id !== data.best.nearest_paid.location_id ||
      rows[0]?.station_id !== data.best.nearest_paid.station_id)
  ) {
    const n = data.best.nearest_paid;
    line(
      statusLine,
      "Nearest paid",
      short(n) + " · " + money(n.estimated_total_cad) + " · " + km(n),
    );
  }
  rows.forEach((r, i) => {
    const item = make("article"),
      btn = make("button", undefined, "select");
    btn.append(make("strong", i + 1 + ". " + short(r)));
    const price =
      r.estimated_total_cad !== null
        ? money(r.estimated_total_cad)
        : key === "conditional_free"
          ? "$0 if eligible"
          : key === "event_rates"
            ? "Check rate"
            : key === "check_price" ? "Check price" : "Unverified";
    btn.append(
      make(
        "span",
        price,
        "price" + (r.estimated_total_cad === null ? " smallprice" : ""),
      ),
    );
    const sub =
      r.kind === "street_meter"
        ? [r.side, r.payment_zone ? "Zone " + r.payment_zone : r.name]
            .filter(Boolean)
            .join(" · ")
        : r.topic
          ? r.topic.startsWith("reddit")
            ? "Reddit report"
            : "Local report"
          : r.name +
            (r.lot_number && !r.station_id ? " · Lot " + r.lot_number : "");
    btn.append(make("span", sub, "name"), make("span", km(r) + " drive", "km"));
    if (r.price_basis === "conflicting_rates") {
      btn.append(make("span", "Conflicting published rates", "badge confirm"));
    } else if (r.meter_payment?.needs_confirmation) {
      btn.append(make("span", r.meter_payment.paid_minutes + " min in paid hours · Minimum may apply", "badge confirm"));
    } else if (r.breakdown?.length === 1 && purchaseLabel(r.breakdown[0])) {
      btn.append(make("span", purchaseLabel(r.breakdown[0]), "badge"));
    } else if (r.breakdown?.length > 1 && r.kind !== "street_meter") {
      btn.append(make("span", "Rate changes at " + r.breakdown[1].from, "badge"));
    }
    if (r.discount)
      btn.append(
        make(
          "span",
          r.discount + (r.savings_cad ? " · Save " + money(r.savings_cad) : ""),
          "badge",
        ),
      );
    btn.onclick = () => {
      selectRow(i);
      fit();
    };
    item.append(btn);
    cards.append(item);
  });
  $("fine").replaceChildren();
  if (data.counts[key] > rows.length)
    line(
      $("fine"),
      "",
      "Showing " + rows.length + " of " + data.counts[key] + " matches.",
    );
  for (const n of data.notices) line($("fine"), "", n);
  line(
    $("fine"),
    "",
    "Parking data checked " +
      data.as_of +
      ". Contains information licensed under the Open Government Licence – Vancouver.",
  );
  $("results").scrollTop = 0;
  selectRow(0);
}
function closeSuggestions() {
  ++suggestNumber;
  clearTimeout(debounce);
  suggestions.hidden = true;
}
function choices(items) {
  suggestions.replaceChildren();
  for (const item of items || []) {
    const btn = make("button", item.label);
    btn.type = "button";
    const duplicate = items.filter((o) => o.label === item.label).length > 1;
    btn.append(
      make(
        "small",
        item.source +
          (duplicate
            ? " · " +
              item.latitude.toFixed(5) +
              ", " +
              item.longitude.toFixed(5)
            : ""),
      ),
    );
    btn.onclick = () => {
      address.value = item.label;
      chosenLabel = item.label;
      where = duplicate || item.label.includes(" · ") || item.source === "intersection"
        ? {latitude: item.latitude, longitude: item.longitude}
        : {address: item.label};
      search();
    };
    suggestions.append(btn);
  }
  suggestions.hidden = !suggestions.childElementCount;
}
function clearResults() {
  data = null;
  $("timing").hidden = true;
  $("timing").replaceChildren();
  $("timing").classList.remove("applied");
  markers = [];
  cards.replaceChildren();
  tabs.replaceChildren();
  $("fine").replaceChildren();
  $("route").hidden = true;
  redraw();
}
function invalidate(message) {
  ++searchNumber;
  clearResults();
  statusLine.className = "";
  statusLine.textContent = message;
}
async function search(previous = null) {
  const current = ++searchNumber;
  if (!$("filters").reportValidity()) {
    invalidate("Check the arrival time and search settings.");
    return;
  }
  closeSuggestions();
  const input = {
    ...where,
    arrival: $("arrival").value,
    duration_minutes: Number($("duration").value),
    radius_km: parseFloat($("radius").value),
    event: $("event").checked ? "event" : "unknown",
    sort: $("sort").value,
    limit: 8,
  };
  statusLine.className = "";
  statusLine.textContent = "Comparing parking options…";
  clearResults();
  try {
    const result = await request("/api/search", input);
    if (current !== searchNumber) return;
    data = result;
    pin = xy(data.origin.latitude, data.origin.longitude);
    const isPin = data.origin.source === "pin";
    const label =
      isPin && !address.value
        ? data.origin.nearby_address
          ? "Near " + data.origin.nearby_address.replace(", Vancouver, BC", "")
          : data.origin.road
        : address.value;
    $("mapnote").textContent = label + " · Drag pin or tap map";
    showTiming(previous);
    const first = ["no_meter_fee", "paid", "check_price", "event_rates",
      "conditional_free", "community_tips"].find((key) => data.counts[key]) || "paid";
    showGroup(first);
    fit();
  } catch (error) {
    if (current !== searchNumber) return;
    statusLine.className = "error";
    statusLine.textContent = error.message;
    $("mapnote").textContent = "Tap the map or enter a different address";
    if (error.choices?.length) choices(error.choices);
  }
}
$("filters").onsubmit = (ev) => {
  ev.preventDefault();
  const text = address.value.trim();
  if (text && text !== chosenLabel) where = { address: text };
  else if (!text && pin) where = ll(...pin);
  search();
};
for (const id of ["arrival", "duration", "radius", "event", "sort"])
  $(id).onchange = () => {
    if (address.value.trim() && address.value.trim() !== chosenLabel)
      where = { address: address.value.trim() };
    else if (!address.value.trim() && pin) where = ll(...pin);
    search();
  };
$("arrival").oninput = () => invalidate("Confirm the arrival time to update results.");
address.oninput = () => {
  invalidate("Choose a suggestion or press Search.");
  chosenLabel = "";
  closeSuggestions();
  const q = address.value.trim(),
    seq = suggestNumber;
  if (q.length < 2) return;
  debounce = setTimeout(async () => {
    try {
      const body = await request("/api/suggest?q=" + encodeURIComponent(q));
      if (seq === suggestNumber) choices(body.suggestions);
    } catch {
      if (seq === suggestNumber) closeSuggestions();
    }
  }, 150);
};
document.addEventListener("pointerdown", (e) => {
  if (!e.target.closest(".searchbox")) closeSuggestions();
});
document.addEventListener("keydown", (e) => {
  if (e.key === "Escape") closeSuggestions();
  if (e.key === "ArrowDown" && e.target === address && !suggestions.hidden) {
    e.preventDefault();
    suggestions.firstChild?.focus();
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
  if (!pin) {
    draw();
    return;
  }
  const bounds = [
    pin,
    ...options().map((v) => xy(v.latitude, v.longitude)),
    ...(selected()?.road_path || []).map((v) => xy(...v)),
  ];
  const xs = bounds.map((v) => v[0]),
    ys = bounds.map((v) => v[1]);
  const left = Math.min(...xs),
    right = Math.max(...xs),
    top = Math.min(...ys),
    bottom = Math.max(...ys);
  const narrow = H < 420;
  scale = Math.min(
    1.55,
    Math.max(
      0.045,
      Math.min(
        (W - (narrow ? 95 : 170)) / Math.max(320, right - left),
        (H - (narrow ? 142 : 210)) / Math.max(280, bottom - top),
      ),
    ),
  );
  center = [
    (left + right) / 2 + (narrow ? 11 : 0) / scale,
    (top + bottom) / 2 - (narrow ? 15 : 5) / scale,
  ];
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
    ctx.font = (main ? "600 11px" : "10px") + " -apple-system, sans-serif";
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
function draw() {
  mapBase();
  markers = [];
  if (!pin) return;
  const origin = screen(pin);
  const r = selected();
  if (r) {
    const end = screen(xy(r.latitude, r.longitude));
    const track = r.road_path.map((p) => screen(xy(...p)));
    linePath([origin, track[0]], "#596b71", 2, [3, 5]);
    linePath([track[track.length - 1], end], "#596b71", 2, [3, 5]);
    linePath(track, "#ffffff", 8);
    linePath(track, "#126cce", 4.5);
  }
  // Offset overlapping markers for touch hit targets. Thin stems mark their actual position.
  options()
    .map((v, i) => ({ pt: screen(xy(v.latitude, v.longitude)), i }))
    .sort((a, b) => Number(b.i === active) - Number(a.i === active))
    .forEach(({ pt, i }) => {
      let label = pt;
      for (let k = 0; k < 48; k++) {
        if (
          !(
            label[1] > H - 72 &&
            Math.abs(label[0] - W / 2) < Math.min(194, W * 0.43)
          ) &&
          !(label[0] > W - 75 && label[1] < 160) &&
          gap(label, [origin[0], origin[1] - 14]) > 39 &&
          !markers.some((m) => gap(label, m.label) < 33)
        )
          break;
        const angle = k * Math.PI * 0.61,
          offset = 34 + Math.floor(k / 7) * 15;
        label = [
          Math.max(20, Math.min(W - 20, pt[0] + Math.cos(angle) * offset)),
          Math.max(26, Math.min(H - 26, pt[1] + Math.sin(angle) * offset)),
        ];
      }
      markers.push({ pt, label, i });
    });
  for (const { label, pt, i } of [...markers].reverse()) {
    const [x, y] = label,
      on = i === active;
    if (label !== pt) {
      linePath([pt, label], "#40736d", 1.5);
      circle(...pt, 3, "#087665", "#fff", 1);
    }
    circle(
      x,
      y,
      on ? 17 : 14,
      on ? "#096c5e" : "#fff",
      on ? "#fff" : "#087665",
      on ? 3 : 2,
    );
    ctx.fillStyle = on ? "white" : "#05685b";
    ctx.font = "bold 13px sans-serif";
    ctx.textAlign = "center";
    ctx.textBaseline = "middle";
    ctx.fillText(String(i + 1), x, y + 1);
  }
  const [ox, oy] = origin;
  ctx.save();
  ctx.translate(ox, oy);
  ctx.beginPath();
  ctx.moveTo(0, 0);
  ctx.bezierCurveTo(-3, -7, -16, -16, -16, -26);
  ctx.arc(0, -26, 16, Math.PI, 2 * Math.PI);
  ctx.bezierCurveTo(16, -16, 3, -7, 0, 0);
  ctx.fillStyle = "#e95436";
  ctx.fill();
  ctx.strokeStyle = "#fff";
  ctx.lineWidth = 2.5;
  ctx.stroke();
  circle(0, -26, 6, "#fff");
  ctx.restore();
}
function zoomBy(factor, p = [W / 2, H / 2]) {
  const before = world(p);
  scale = Math.min(5, Math.max(0.04, scale * factor));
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
  const drag = base && gap([base[0], base[1] - 18], p) < 30;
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
  if (!g.moved && g.drag) {
    invalidate("Release the pin to update parking.");
    closeSuggestions();
  }
  g.moved = true;
  if (g.drag) pin = world(g.base.map((v, i) => v + p[i] - g.p[i]));
  else center = g.center.map((v, i) => v - (p[i] - g.p[i]) / scale);
  redraw();
};
canvas.onpointercancel = (e) => {
  if (gesture?.id === e.pointerId) {
    const restore = gesture.drag && gesture.moved;
    pin = gesture.original;
    gesture = null;
    draw();
    if (restore) search();
  }
};
canvas.onpointerup = (e) => {
  const g = gesture;
  if (!g || g.id !== e.pointerId) return;
  gesture = null;
  if (!g.moved) {
    if (g.drag) return;
    const marker = markers.find((m) => gap(m.label, g.p) < 19);
    if (marker) {
      selectRow(marker.i, true);
      return;
    }
    pin = world(g.p);
  } else if (!g.drag) return;
  where = ll(...pin);
  chosenLabel = "";
  address.value = "";
  address.placeholder = "Dropped pin · type an address";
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
    const [meta, map] = await Promise.all([
      request("/api/health"),
      request("/api/map"),
    ]);
    if (!$("arrival").value) $("arrival").value = meta.default_arrival;
    $("snapshot").textContent =
      "CAD  ·  Rates checked " + meta.data_date + "  ·  No live vacancy data";
    paths = Object.fromEntries(
      Object.entries(map.paths).map(([k, v]) => [k, new Path2D(v)]),
    );
    labels = map.labels;
    draw();
    if (!searchNumber) {
      address.value = where.address;
      await search();
    } else if (data) fit();
  } catch (err) {
    statusLine.textContent = "Could not load the local service. " + err.message;
  }
}
start();
