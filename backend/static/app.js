"use strict";
const $ = id => document.getElementById(id);
const address = $("address"), list = $("list"), cards = $("cards");
const statusLine = $("status"), suggestions = $("suggestions");
const notes = $("notes"), tips = $("tips"), timing = $("timing");
let lastInput = null;
let data = null, active = 0, expanded = -1, showDrive = false;
let where = { address: "Rogers Arena" }, chosenLabel = where.address;
let searchNumber = 0, suggestNumber = 0, debounce, controller;
const options = () => data?.options || [];
const selected = () => options()[active];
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
  btn.onclick = () => tryArrival(arrival,focus);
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
  if (r.comparison?.difference_cad>0) {
    const ref=r.comparison;
    const where=ref.reference_address ? " at "+short(ref.reference_address) : "";
    line(d,"Compared with the shortest walk",ref.reference_walk_minutes+" min"+where+" · "+shortMoney(ref.reference_cost)+" total.");
  } else if (timeSavedAgainstCheapest(r)) {
    const cheap=data.recommendations.Cheapest;
    line(d,"Compared with the cheapest spot",cheap.walk_minutes+" min at "+short(cheap.address)+" · "+shortMoney(cheap.total)+" total.");
  }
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
function timeSavedAgainstCheapest(r) {
  const cheap=data.recommendations.Cheapest;
  if (!r.badges.includes("Best Value") || !cheap || cheap.walk_minutes==null ||
      r.walk.minutes==null || !canCompare(r)) return "";
  const extra=(Math.round(r.estimated_total_cad*100)-Math.round(cheap.total*100))/100;
  const saved=cheap.walk_minutes-r.walk.minutes;
  return extra>0 && saved>0 ? saved+" min closer · "+shortMoney(extra)+" more than cheapest" : "";
}
function rowItem(r, i) {
  const item = make("article", undefined, "spot " + r.status);
  if (r.budget_pick) {
    item.classList.add("budget-pick");
    if (!options()[i-1]?.budget_pick) {
      const head=make("div",undefined,"budget-heading");
      const count=options().filter(o=>o.budget_pick).length;
      head.append(make("h3",count===1?"Budget pick":"Budget picks"),
        make("span","Lowest "+(count===1?"price":"prices")+" outside the top "+(i+data.offset)));
      item.append(head);
    }
  }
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
  const best=data.recommendations["Best Value"];
  if (r.budget_pick && best && canCompare(r)) {
    const delta=(Math.round(best.total*100)-Math.round(r.estimated_total_cad*100))/100;
    const price=delta===0?"Same price as #1":shortMoney(Math.abs(delta))+(delta>0?" less":" more")+" than #1";
    const diff=r.walk.minutes!=null && best.walk_minutes!=null ? r.walk.minutes-best.walk_minutes : null;
    const walk=diff==null?"":diff===0?" · same walk time":
      " · "+Math.abs(diff)+" min "+(diff>0?"longer":"shorter")+" walk";
    location.append(make("span",price+walk,delta>0?"saving":"budget-difference"));
  } else if (r.comparison?.explanation) {
    const why=make("span",r.comparison.explanation,"saving trade");
    why.title="Compared with the shortest priced walk · "+shortMoney(r.comparison.reference_cost)+
      " · "+r.comparison.reference_walk_minutes+" min";
    location.append(why);
  } else {
    const why=timeSavedAgainstCheapest(r);
    if (why) location.append(make("span",why,"saving trade"));
  }
  if (r.badges.includes("Best Value")) item.classList.add("best");
  if (r.event_sensitive || r.needs_check || r.status==="confirm") {
    const warning=r.status==="confirm"?"Confirm price before parking":r.needs_check?"Check access or fees":"Regular rate · check events";
    location.append(make("span",warning,"caution"));
  }
  if (r.discount) {
    const saved = r.savings_cad > 0 ? " · "+shortMoney(r.savings_cad)+" off included" : "";
    const label = r.discount.includes(",") ? "Price caps applied" : r.discount;
    location.append(make("span", label + saved, "saving"));
  }
  const price = make("span", shortMoney(r.estimated_total_cad), "price");
  if (r.tax_extra && r.status === "paid") price.append(make("small", "+ tax", "extra-charge"));
  if (r.status!=="confirm" && !r.tax_extra) price.append(make("small","total","extra-charge"));
  btn.append(make("span", String(data.offset + i + 1), "rank"), location, price);
  btn.onclick = () => selectRow(i);
  const toggle = make("button", undefined, "expand");
  toggle.type = "button";
  toggle.setAttribute("aria-label", "Details for " + title);
  toggle.setAttribute("aria-controls", "detail-" + i);
  toggle.onclick = () => selectRow(i, true);
  // Build the full price chart and directions only when a row is opened.
  const more = make("div",undefined,"extra");
  more.id="detail-"+i;
  more.hidden=true;
  const commands=make("div",undefined,"row-actions");
  const detailButton=action("Details",()=>selectRow(i,true));
  detailButton.setAttribute("aria-controls",more.id);
  commands.append(action("Directions",()=>directions(r),"primary"),detailButton,action("Park here",()=>beginParking(r)));
  item.append(btn, toggle, commands, more);
  return item;
}
// Both tabs use the same route, price hierarchy and source disclosure.
function tipCard(t, amount, note, tone="") {
  const card=make("article",undefined,"community-card "+t.type);
  const head=make("div",undefined,"community-head");
  const title=make("div"), place=shortAddress(t);
  let name=t.name?.split(" · ")[0].trim();
  if (!name || !t.name.includes(" · ") && t.type!=="offer" && t.type!=="event") name=place;
  title.append(make("h3",name));
  if (name.toLowerCase()!==place.toLowerCase() && !name.includes(place)) title.append(make("p",place));
  const cost=make("div",undefined,"community-price "+tone);
  cost.append(make("strong",amount));
  if (note) cost.append(make("small",note));
  head.append(title,cost);
  const info=make("div",undefined,"community-meta");
  const route=t.walk?.directions_url;
  const label=t.walk?.minutes!=null ? walkLabel(t) :
    Number.isFinite(t.straight_line_m) ? distanceLabel(t.straight_line_m)+" straight line · walk unknown" : "Walk unavailable";
  if (route && /^https?:\/\//i.test(route)) {
    const a=make("a",label,"tip-walk");
    const icon=$("directions").querySelector("svg")?.cloneNode(true);
    if (icon) a.prepend(icon);
    a.href=route;
    a.target="_blank";
    a.rel="noopener noreferrer";
    a.setAttribute("aria-label",label+". Walking directions to "+short(data.destination.label));
    info.append(a);
  } else info.append(make("span",label,"tip-walk"));
  card.append(head,info);
  return card;
}
function tipFooter(card,t) {
  const q=t.quote, foot=make("div",undefined,"community-foot");
  const more=make("details");
  more.append(make("summary","Details & sources"));
  if (t.reported_terms) line(more,"Reported",t.reported_terms);
  if (t.review) line(more,"Check",t.review);
  if (t.conditions) line(more,"Terms",t.conditions);
  if (t.rates?.length) line(more,"Event rates",eventRate(t.rates));
  for (const offer of t.offers || []) line(more,offer.eligibility,offer.conditions);
  if (t.source_checked_on) more.append(make("small","Source checked "+t.source_checked_on,"checked"));
  const source=q?.source_url || t.rates?.[0]?.source_url;
  links(more,[t.type==="reddit"?"Original post":"Source",t.source_url],
    ["Rates",source!==t.source_url ? source : null],
    ["Check terms",t.cross_check!==source?t.cross_check:null],
    ...(t.offers || []).map(o=>["Offer terms",o.source_url]),["Parking pin",t.map_url]);
  foot.append(more);
  if (q?.option_id && selected()?.id!==q.option_id)
    foot.append(action("Show on map",()=>findOption(q.option_id),"view-spot"));
  card.append(foot);
  notes.append(card);
}
function addOffer(card,t) {
  const limit=t.limit_minutes ? " · up to "+t.limit_minutes+" min":"";
  card.append(make("strong",(t.eligibility || "Eligible visitors")+limit,"offer-eligibility"));
  // Keep every condition available, with the action needed at arrival first.
  const steps=(t.conditions || "").match(/[^.]+(?:\.|$)/g)?.map(s=>s.trim()) || [];
  const actionText=steps.find(s=>/^Register (the |your )?plate\b/i.test(s));
  const extra=steps.filter(s=>s!==actionText && !/^(Use the .*parkade|Clinic address is )/i.test(s));
  line(card,"",actionText && !extra.length?actionText:t.conditions || "Confirm eligibility at the entrance.");
  const times=[t.days && !["daily","unspecified"].includes(t.days) ? t.days.replaceAll("_"," ") : "",
    t.from && "from "+clock(t.from), t.until && "until "+clock(t.until),
    t.valid_through && "through "+t.valid_through].filter(Boolean);
  if (times.length) line(card,"",times.join(" · "));
}
function reportSummary(t) {
  // Full report and correction stay together in Details. Never use the
  // reported price or a possible refund in a calculation.
  const terms=t.reported_terms || "", check=t.review || "";
  if (t.topic==="reddit_offer_unconfirmed" || t.topic==="possible_customer_free") {
    if (/refund/i.test(terms)) {
      const deal=/first hour refunded with purchase/i.test(terms)?"Ask if a purchase covers the first hour.":"Ask the store before you pay.";
      return "Shopper refund unconfirmed. "+deal;
    }
    if (/validat/i.test(terms+check))
      return "Ask the store which stalls qualify and how much you must spend. Validation is unconfirmed.";
    return "Shopper parking is unconfirmed. Ask the store about time limits and registration.";
  }
  if (t.topic==="possible_free_curb" && /mixed restrictions/i.test(check))
    return "Some spaces may be free. Check the fee and time limit on your sign. The pin marks the area.";
  if (/membership alone does not qualify/i.test(check))
    return "Membership alone won’t cover parking. Check the play, points and registration requirements.";
  if (/two hours for registered mall patrons/i.test(check) && /non-patrons pay/i.test(check))
    return "Registered mall customers may qualify for two hours. Theatre validation covers the screening. Other visitors pay from arrival.";
  return check || "Confirm fees and restrictions at the entrance.";
}
function eventAmount(t) {
  if (t.rates?.length!==1) return "Check rate";
  const r=t.rates[0];
  if (!Number.isFinite(r.amount_cad)) return "Check rate";
  const high=Number.isFinite(r.upper_amount_cad)?"–"+shortMoney(r.upper_amount_cad):"";
  return shortMoney(r.amount_cad)+high+(r.minutes?" / "+r.minutes+" min":r.product==="event_hourly"?"/h":"");
}
function otherNotes() {
  for (const t of data.tips || []) {
    let card;
    if (t.type==="offer") {
      card=tipCard(t,"No fee","if eligible","conditional");
      addOffer(card,t);
    } else if (t.type==="event") {
      card=tipCard(t,eventAmount(t),"event rate","check");
      line(card,"",t.rates?.length===1 && t.rates[0].terms ? t.rates[0].terms :
        "Special pricing may replace the regular rate. Confirm the price for your event.");
    } else {
      const curb=["possible_free_curb","local_curb_report"].includes(t.topic);
      card=tipCard(t,curb?"Check signs":"Check price","unverified","check");
      line(card,"",reportSummary(t));
    }
    tipFooter(card,t);
  }
}
// Compare like-for-like estimates only. Never turn an unverified post or
// a conditional customer discount into a price.
function priceDifference(t) {
  const r=selected(), q=t.quote;
  if (!q || !r || r.location_id===q.location_id || r.needs_check || q.tax_extra || r.tax_extra ||
      !Number.isFinite(r.estimated_total_cad) || !Number.isFinite(q.total_cad)) return null;
  return (Math.round(r.estimated_total_cad*100)-Math.round(q.total_cad*100))/100;
}
function compareTip() {
  if (!notes.hidden || tips.hidden) return;
  const best=Math.max(0,...(data.reddit || []).map(t=>priceDifference(t) ?? 0));
  tips.textContent="Community tips";
  if (best>0) {
    tips.append(make("span",shortMoney(best)+" cheaper","difference"));
    tips.title="Estimated regular price compared with "+shortAddress(selected());
  } else tips.removeAttribute("title");
}
function findOption(id) {
  const i=options().findIndex(o=>o.id===id);
  if (!notes.hidden) setPanel(false);
  if (mobile()) sheet(1);
  if (i<0) {search(0,id);return;}
  showDrive=false;
  selectRow(i);
  const row=cards.children[i];
  list.scrollTop=row.offsetTop;
  row.querySelector(".select").focus({preventScroll:true});
}
function comparisonText(t,delta) {
  const price=delta===0 ? "Same price" : shortMoney(Math.abs(delta))+(delta>0?" cheaper":" more");
  const a=t.walk?.minutes, b=selected()?.walk?.minutes;
  if (a==null || b==null) return price;
  if (a===b) return price+" · same walk time";
  return price+" · "+Math.abs(a-b)+" min "+(a>b?"longer":"shorter")+" walk";
}
function communityNotes() {
  for (const t of data.reddit || []) {
    const q=t.quote, delta=priceDifference(t);
    const card=q ? tipCard(t,shortMoney(q.total_cad),q.tax_extra?"+ tax":q.event_sensitive?"regular rate":"for your stay") :
      tipCard(t,t.topic==="reddit_curb_report"?"Check signs":"Check price","unverified","check");
    if (q) {
      if (selected()?.location_id===q.location_id)
        card.querySelector(".community-meta").append(make("span","Your pick","current-pick"));
      else if (delta!==null) card.append(make("strong",comparisonText(t,delta),delta>0?"saving":"comparison"));
      line(card,"",q.rate_reason);
    }
    for (const offer of t.offers || []) addOffer(card,offer);
    const unconfirmed=t.topic==="reddit_offer_unconfirmed";
    if (t.review || unconfirmed || !q && !t.offers?.length)
      card.append(make("p",reportSummary(t),unconfirmed?"tip-caution":""));
    if ((q?.event_sensitive || data.event_parking) && !/event/i.test(t.review||""))
      card.append(make("p","Check the event rate before parking.","tip-caution"));
    tipFooter(card,t);
  }
}
function showNotes(community = !!data.reddit?.length) {
  notes.replaceChildren();
  if (data.reddit?.length && data.tips?.length) {
    const tabs=make("div",undefined,"tip-switch");
    for(const [label,first] of [["Nearby",true],["Offers & rates",false]]) {
      const b=action(label,()=>{
        showNotes(first);
        notes.querySelector('[aria-pressed="true"]').focus({preventScroll:true});
      },"tab");
      b.setAttribute("aria-pressed",String(community===first));
      tabs.append(b);
    }
    notes.append(tabs);
  }
  if (community) {
    const r=selected(),intro=make("div",undefined,"tip-reference");
    if (r) {
      intro.append(make("strong","Your pick · "+shortAddress(r)),
        make("span",shortMoney(r.estimated_total_cad)+(r.tax_extra?" + tax":"")+" · "+walkLabel(r)));
    }
    intro.append(make("small","Prices cover your stay. Unconfirmed discounts are excluded."));
    notes.append(intro);
    communityNotes();
  } else {
    const intro=make("div",undefined,"tip-reference");
    const reportsOnly=data.tips.every(t=>t.type==="report");
    intro.append(make("strong",reportsOnly?"Nearby reports":"Offers & rates nearby"),
      make("small",(reportsOnly?"Check the signs. ":"Check who qualifies. ")+
        "Walking times are to "+short(data.destination.label)+"."));
    notes.append(intro);
    otherNotes();
  }
  if (selected()) {
    const own=make("div",undefined,"local-note");
    own.append(make("b","Your notes"),make("small","Private to this browser."),
      action("Add a report",()=>reportForm(selected())),action("View reports",reviewReports));
    notes.append(own);
  }
  list.scrollTop=0;
}
function updateHeading(open) {
  const deals=open ? [] : options().filter(o=>o.budget_pick);
  const heading=open ? "Community tips" : options().length ? options().length+
    (deals.length?" spots":options().length===1?" parking option":" parking options") : "No matches";
  $("stats").replaceChildren(make("b",heading));
  if (deals.length) {
    const jump=action(deals.length+(deals.length===1?" budget pick":" budget picks")+" ↓",()=>{
      if (mobile()) sheet(2);
      const row=cards.querySelector(".budget-pick");
      list.scrollTop=row.offsetTop;
      row.querySelector(".select").focus({preventScroll:true});
    },"budget-jump");
    $("stats").append(jump);
  } else if (!open && !mobile()) $("stats").append(make("span",timeRange(data.arrival,data.departure),"stay-time"));
  $("summary").textContent=heading;
}
let communityReturn=null;
function setPanel(open) {
  if (open) {
    communityReturn={results:data,scroll:list.scrollTop,level:sheetLevel()};
    if (mobile()) sheet(2);
  }
  tips.setAttribute("aria-expanded", String(open));
  tips.textContent = open ? "Back to parking" : "Community tips";
  tips.removeAttribute("title");
  $("pager").hidden=open||!$("pager").childElementCount;
  $("picks").hidden=$("context").hidden=open;
  cards.hidden = open;
  notes.hidden = !open;
  timing.hidden = open || !timing.childElementCount;
  $("fine").hidden = open || !options().length;
  statusLine.hidden = open;
  updateHeading(open);
  if (open) showNotes();
  compareTip();
  if (!open) {
    const back=communityReturn?.results===data ? communityReturn : null;
    if (back && mobile() && sheetLevel()===2) sheet(back.level);
    list.scrollTop=back?.scroll ?? 0;
    communityReturn=null;
  }
}
tips.onclick=()=>{if (data) setPanel(notes.hidden);};
let previousTime=null;
function tryArrival(arrival,focus="",duration=data?.duration_minutes) {
  if (!data || list.hasAttribute("aria-busy")) return;
  const undo={arrival:data.arrival,id:selected()?.id || "",duration:data.duration_minutes};
  $("arrival").value=arrival;
  $("duration").value=String(duration);
  search(0,focus,null,undo);
}
function undoArrival() {
  if (!previousTime) return;
  const prev=previousTime;
  $("arrival").value=prev.arrival;
  $("duration").value=String(prev.duration);
  search(0,prev.id);
}
const atTime=value=>clock(value)+(value.slice(0,10)!==data.arrival.slice(0,10)?" next day":"");
function howLong(minutes) {
  const h=Math.floor(minutes/60), m=minutes%60;
  return [h?h+"h":"",m?m+" min":""].filter(Boolean).join(" ");
}
const waitLabel=minutes=>data.arrival<vancouverNow() ? howLong(minutes)+" later" : "Wait "+howLong(minutes);
const canCompare=r=>!!r && Number.isFinite(r.estimated_total_cad) && !r.needs_check && !r.tax_extra;
function elsewhere(r) {
  const next=data.free_later;
  if (!next || r?.status==="waived" || r?.later?.estimated_total_cad===0) return null;
  return {...next, same:!!r && next.id===r.id, savings_cad:canCompare(r)?r.estimated_total_cad:null};
}
function usefulWaits(r) {
  const steps=r?.time_savings || [];
  // Avoid crowding the card with penny differences near a rate boundary.
  return steps.filter((s,i)=>s.savings_cad>=.25 || i===steps.length-1);
}
function quickWait(r) {
  // A short alternative is useful when the cheapest start is hours away.
  const steps=usefulWaits(r).slice(0,-1);
  if (!steps.length) return null;
  const target=Math.min(60,r.later.wait_minutes/2);
  return steps.reduce((best,s)=>Math.abs(s.wait_minutes-target)<Math.abs(best.wait_minutes-target)?s:best);
}
function walkChange(r,spot) {
  const a=r?.walk?.minutes, b=spot.walk_minutes;
  if (b==null) return "Walk unavailable";
  if (a==null) return b+" min walk";
  if (a===b) return b+" min walk · same time";
  return b+" min walk · "+Math.abs(b-a)+" min "+(b>a?"longer":"shorter");
}
function showSavings() {
  if (!data || list.hasAttribute("aria-busy")) return;
  const r=selected(), earliest=data.arrival, base=data, steps=usefulWaits(r), nearby=elsewhere(r);
  const content=panel("Ways to save");
  const deck=make("div",undefined,"save-deck");
  const lead=make("div",undefined,"save-current");
  lead.append(make("strong",r?shortAddress(r):short(data.destination.label)),
    make("span",tripDay(earliest)+" · "+clock(earliest)+" · "+howLong(data.duration_minutes)+
      (r?" · "+shortMoney(r.estimated_total_cad)+(r.tax_extra?" + tax":""):"")));
  const change=action("Compare another date or time",()=>{
    $("panel").close();
    if (data===base) editTime(true);
  },"save-date");
  lead.append(change);
  deck.append(lead);
  function deal(title,info,amount,value,apply,tag) {
    const b=action("",()=>{
      $("panel").close();
      if (data===base) apply();
    },"save-choice");
    b.dataset.kind=tag;
    const left=make("span"),right=make("span");
    left.append(make("strong",title),make("small",info));
    right.append(make("strong",amount>0?"Save "+shortMoney(amount):"Try time"),make("small",value));
    b.append(left,right);
    return b;
  }
  function waitRow(s) {
    return deal("Try "+atTime(s.arrival),waitLabel(s.wait_minutes),s.savings_cad,
      s.estimated_total_cad===0?"No meter fee":shortMoney(s.estimated_total_cad)+" total",
      ()=>tryArrival(s.arrival,r.id),"wait");
  }
  if (steps.length) {
    deck.append(make("h3","Arrive later here"));
    // First real saving, a shorter wait and the lowest total. Keep the
    // remaining valid starts one tap away, in chronological order.
    const halfway=quickWait(r);
    const featured=new Set([steps[0],halfway,steps.at(-1)]);
    if (steps.length>3 && steps.at(-1).wait_minutes-steps.at(-2).wait_minutes<=15) featured.add(steps.at(-2));
    const featuredRows=make("div",undefined,"save-list");
    const fill=all=>{
      featuredRows.replaceChildren(...steps.filter(s=>all || featured.has(s)).map(waitRow));
    };
    fill(false);
    deck.append(featuredRows);
    if (steps.some(s=>!featured.has(s))) {
      const expand=action("Show all cheaper times",()=>{
        const open=expand.getAttribute("aria-expanded")!=="true";
        fill(open);
        expand.textContent=open?"Show fewer times":"Show all cheaper times";
        expand.setAttribute("aria-expanded",String(open));
      },"link");
      expand.setAttribute("aria-expanded","false");
      deck.append(expand);
    }
  }
  if (r?.cheaper_spots?.length) {
    deck.append(make("h3","Park nearby at "+clock(earliest)));
    for (const spot of r.cheaper_spots) {
      deck.append(deal(shortAddress(spot),walkChange(r,spot),spot.savings_cad,
        shortMoney(spot.estimated_total_cad)+(spot.event_sensitive?" regular":" total"),
        ()=>tryArrival(earliest,spot.id),"spot"));
    }
  }
  if (nearby) {
    deck.append(make("h3","Try "+atTime(nearby.arrival)+(nearby.same?" here":" nearby")),
      deal(nearby.address?shortAddress(nearby):"Nearby meters",waitLabel(nearby.wait_minutes)+
        (nearby.walk_minutes!=null?" · "+nearby.walk_minutes+" min walk":""),
        nearby.savings_cad,"No meter fee",()=>tryArrival(nearby.arrival,nearby.id),"nearby"));
  }
  if (!steps.length && !nearby && !r?.cheaper_spots?.length) {
    line(deck,"",r?.status==="waived"?"This stay already has no meter fee.":
      canCompare(r)?"No lower price found for these times and spots. Try another date or time.":
      "There’s no confirmed total to compare. Try another arrival time.");
  }
  if (previousTime) deck.append(action("Undo last change",()=>{$("panel").close();undoArrival();}));
  line(deck,"","Estimates cover the same length of stay. Check posted signs and event rates.");
  content.append(deck);
}
function showTiming() {
  timing.replaceChildren();
  const r=selected(), later=r?.later, nearby=elsewhere(r), other=r?.cheaper_spots?.[0];
  const primary=make("div",undefined,"main-deal");
  function offer(title,detail,control) {
    const copy=make("div",undefined,"time-offer");
    copy.append(make("strong",title),make("span",detail));
    primary.append(copy,control);
  }
  if (previousTime) {
    const day=previousTime.arrival.slice(0,10)!==data.arrival.slice(0,10)?tripDay(data.arrival)+" · ":"";
    const message=previousTime.arrival!==data.arrival?"Arrival · "+day+clock(data.arrival):
      previousTime.duration!==data.duration_minutes?"Stay · "+howLong(data.duration_minutes):"Parking changed";
    const undo=action("Undo",undoArrival,"undo-deal");
    undo.setAttribute("aria-label","Undo change and return to "+clock(previousTime.arrival));
    const line=make("div",undefined,"save-undo");
    line.append(make("span",message),undo);
    timing.append(line);
  }
  if (later?.savings_cad>0) {
    offer("Save "+shortMoney(later.savings_cad)+" here",waitLabel(later.wait_minutes)+" · "+
      (later.estimated_total_cad===0?"No meter fee":shortMoney(later.estimated_total_cad)+" total"),
      rateButton("Try "+atTime(later.arrival),later.arrival,r.id));
  } else if (nearby) {
    const where=nearby.same?" here":" nearby";
    offer((nearby.savings_cad?"Save "+shortMoney(nearby.savings_cad):"No meter fee")+where,
      waitLabel(nearby.wait_minutes)+(nearby.address?" · "+shortAddress(nearby):""),
      rateButton("Try "+atTime(nearby.arrival),nearby.arrival,nearby.id));
  } else if (other) {
    offer("Save "+shortMoney(other.savings_cad)+" nearby",shortAddress(other)+" · "+other.walk_minutes+" min walk",
      action("Show spot",()=>tryArrival(data.arrival,other.id),"try"));
  }
  if (primary.childElementCount) timing.append(primary);
  const bar=make("div",undefined,"save-tools"), quick=quickWait(r);
  if (quick) {
    bar.append(action(atTime(quick.arrival)+" · Save "+shortMoney(quick.savings_cad),
      ()=>tryArrival(quick.arrival,r.id),"short-wait"));
  } else if (!primary.childElementCount && !previousTime) {
    bar.append(make("span",r?.status==="waived"?"No meter fee":"Compare arrival times"));
  }
  const more=action("Ways to save",showSavings,"ways");
  more.setAttribute("aria-haspopup","dialog");
  bar.append(more);
  timing.append(bar);
  timing.hidden=!notes.hidden;
}
function selectRow(index, toggle = false, fromMap = false, initial = false) {
  const changed = active!==index;
  if (fromMap && !notes.hidden) setPanel(false);
  active = index;
  if (!initial && selected() && (changed || fromMap)) {
    highlightPoint(xy(selected().latitude,selected().longitude),"#087665");
  }
  expanded = fromMap || (toggle && index !== expanded) ? index : -1;
  if (fromMap && mobile() && !sheetLevel()) sheet(1);
  if (fromMap && document.body.classList.contains("collapsed")) $("collapse").click();
  const detail=cards.children[expanded]?.querySelector(".extra");
  if (detail && !detail.childElementCount) detail.replaceWith(details(options()[expanded],expanded));
  [...cards.children].forEach((el, i) => {
    el.classList.toggle("active", i === active);
    el.querySelector(".select").setAttribute("aria-pressed", String(i === active));
    el.querySelector(".expand").setAttribute("aria-expanded", String(i === expanded));
    el.querySelector(".extra").hidden = i !== expanded;
    el.querySelector(".row-actions .link").textContent=i===expanded?"Less":"Details";
    el.querySelector(".row-actions .link").setAttribute("aria-expanded",String(i===expanded));
  });
  const row = cards.children[index];
  // Keep the time offer next to its price, even when the selected spot
  // moves to a different rank after a time change.
  if (row) row.querySelector(".row-actions").before(timing);
  else cards.before(timing);
  showTiming();
  if ((toggle || fromMap || (changed && !initial)) && row) {
    const box = list.getBoundingClientRect(), rect = row.getBoundingClientRect();
    if (rect.top < box.top) list.scrollTop += rect.top - box.top;
    else if (rect.bottom > box.bottom) list.scrollTop += Math.min(rect.bottom - box.bottom, rect.top - box.top);
  }
  updateRoute();
  compareTip();
  // Expanding details, choosing a visible marker or switching filters should
  // never undo a pan. Only fit a new destination or reveal an offscreen pick.
  if (initial && !manualView && !pointers.size) fit(false);
  else if (changed && !fromMap && !initial && selected()) {
    const [x,y]=screen(xy(selected().latitude,selected().longitude));
    if (x<30 || x>W-30 || y<45 || y>H-86) fit();
    else redraw();
  } else redraw();
}
function updateRoute() {
  const r = selected();
  $("route").hidden = !r;
  if (!r) return;
  $("map-address").textContent = shortAddress(r);
  const distance = showDrive ? (r.driver_m!=null?distanceLabel(r.driver_m)+" from your location":distanceLabel(r.drive_m)+" drive from pin") : walkLabel(r);
  $("map-distance").textContent = distance + " · " + shortMoney(r.estimated_total_cad);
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
  cards.before(timing);
  cards.textContent = "";
  cards.append(...options().map(rowItem));
  const waived = options().some(r => r.status === "waived");
  const uncertain = options().some(r => r.status === "confirm");
  $("fine").textContent = "Walks are approximate. " + (waived ? "No meter fee only where parking is permitted. Check the signs."
    : uncertain ? "Prices need confirmation. These locations are ordered by distance."
    : "Estimated totals in CAD. Check signs and event rates. No live availability.");
  if (!data.reddit?.length) {
    const place = data.destination.source === "landmark" ? data.destination.label : "downtown Vancouver";
    const a = make("a", "Search community posts");
    a.href = "https://www.reddit.com/r/askvan/search/?" + new URLSearchParams({
      q: "cheap free parking " + place, restrict_sr: "on", sort: "relevance",
    });
    a.target = "_blank";
    a.rel = "noopener noreferrer";
    $("fine").append(" ", a);
  }
  $("elapsed").textContent = "Calculated in " + data.calculation_ms.toFixed(2) + " ms.";
  $("elapsed").hidden = true;
  setPanel(false);
  const match=options().findIndex(o=>o.id===focus);
  selectRow(Math.max(0,match),false,false,true);
  if (match>0) list.scrollTop=cards.children[match].offsetTop;
  if (focus && match>=0 && manualView && !pointers.size) {
    const [x,y]=screen(xy(selected().latitude,selected().longitude));
    if (x<30 || x>W-30 || y<45 || y>H-86) fit();
  }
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
  cards.before(timing);
  cards.textContent = "";
  notes.textContent = "";
  $("bar").hidden = timing.hidden = $("route").hidden = true;
  $("elapsed").hidden = $("fine").hidden = true;
  statusLine.hidden = false;
  statusLine.className = "";
  $("summary").textContent="";
  $("search-counts").hidden=true;
  list.scrollTop = 0;
  redraw();
}
async function loadMore(e) {
  if (!data || !lastInput || !notes.hidden || list.hasAttribute("aria-busy")) return;
  const before=data, number=searchNumber, button=e.currentTarget;
  const count=options().length, offset=data.offset+count;
  const input={...lastInput,offset,focus:""};
  button.disabled=true; button.textContent="Loading…";
  try {
    const next=await request("/api/search",input,controller.signal);
    if (before!==data || number!==searchNumber) return;
    if (next.offset!==offset || !next.options.length || next.total!==data.total) {
      message("Parking results have changed. Search again for current options.");
      return;
    }
    const fragment=document.createDocumentFragment();
    next.options.forEach((r,i)=>{
      const row=rowItem(r,count+i);
      row.querySelector(".select").setAttribute("aria-pressed","false");
      row.querySelector(".expand").setAttribute("aria-expanded","false");
      fragment.append(row);
    });
    data.options.push(...next.options);
    cards.append(fragment);
    const scroll=list.scrollTop;
    plannerContext();
    updateHeading(!notes.hidden);
    $("pager").hidden=!notes.hidden||!$("pager").childElementCount;
    list.scrollTop=scroll;
    if (notes.hidden) cards.children[count].querySelector(".select").focus({preventScroll:true});
    redraw();
  } catch (err) {
    if (before===data && number===searchNumber && err.name!=="AbortError") message("Couldn’t load more parking. Try again.");
  } finally {
    button.disabled=false; button.textContent="Show more";
  }
}
async function search(offset=0, focus="", dropped=null, undo=null) {
  syncTrip();
  previousTime=undo;
  if (!$("filters").checkValidity()) {
    list.removeAttribute("aria-busy");
    ++searchNumber; controller?.abort(); $("go").disabled=false;
    clearResults(); statusLine.textContent="Choose a valid Vancouver arrival during 2026 or 2027.";
    if (mobile()) {$("filters").classList.add("editing");$("trip").setAttribute("aria-expanded","true");}
    if (!$("arrival").validity.valid) editTime(); else $("filters").reportValidity();
    return;
  }
  const current = ++searchNumber, cameraAtStart=viewRevision;
  pinPreview=dropped;
  controller?.abort();
  controller = new AbortController();
  closeSuggestions();
  const inputText = address.value.trim();
  if (dropped) {
    // Keep the selected route and destination until the server accepts the pin.
    redraw();
  } else if (inputText && inputText !== chosenLabel) {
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
    view: "planner", ...(dropped ? ll(...dropped) : where), offset,focus,filters:{...filters},
    ...rankingInput(), ...(driver?{driver}:{}),
    arrival: $("arrival").value,
    duration_minutes: Number($("duration").value), radius_km: Number($("radius").value),
    event: $("event").checked ? "event" : "unknown", sort: $("sort").value,
  };
  $("radius-label").textContent = input.sort === "drive" ? "Max drive" : input.sort === "walk" ? "Max walk" : "Radius";
  if (!dropped || !data) {
    clearResults();
    statusLine.textContent = "Finding parking…";
  }
  $("go").disabled=true; list.setAttribute("aria-busy","true"); closeTrip();
  try {
    const result = await request("/api/search", input, controller.signal);
    if (current !== searchNumber) return;
    data = result;
    lastInput=input;
    if (dropped) {
      where=ll(...dropped);
      userSearched=true; privatePin=false;
      chosenLabel=address.value="";
    }
    mapHint("");
    const dest = data.destination;
    const nextPin=xy(dest.latitude,dest.longitude);
    if (cameraAtStart===viewRevision && !dropped && (!pin || gap(nextPin,pin)>.05)) {
      manualView=false;
      heatView=null;
    }
    pin = nextPin;
    if (dropped || inputText === address.value.trim()) {
      if (where.address) address.value = chosenLabel = dest.label;
      address.placeholder = dest.source === "pin" ? dest.label : "Venue, address or intersection";
    }
    $("mapnote").textContent = "Drag to move · Tap to drop a pin";
    syncTrip();
    render(focus);
    if (!privatePin && userSearched) recordRecent(dest);
    if (mobile() && sheetLevel()===0 && !dropped) sheet(1);
  } catch (err) {
    if (current !== searchNumber || err.name === "AbortError") return;
    if (dropped && data) {
      mapHint(err.name==="TypeError"?"Couldn’t reach ParkIO. Your pin is unchanged.":err.message);
      return;
    }
    if (mobile() && !sheetLevel()) sheet(1);
    clearResults();
    statusLine.className = "error";
    statusLine.textContent = err.name==="TypeError"?"Local server unreachable. Check that ParkIO is running.":err.message;
    statusLine.append(action("Retry",()=>search()));
    if (driver) statusLine.append(action("Remove driving origin",()=>{driver=null;search();}));
    $("mapnote").textContent = "Tap the map to set your destination";
    if (err.choices?.length && inputText === address.value.trim()) choices(err.choices);
  } finally {
    if (current===searchNumber) {
      $("go").disabled=false; list.removeAttribute("aria-busy");
      if (!gesture?.drag) pinPreview=null;
      redraw();
    }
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
  pinPreview=null; redraw();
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
