import {
  canCompare, clock, distanceLabel, eventRate, km, money, short, shortMoney, timeRange,
  walkLabel,
} from "./format.js";
import { beginParking, savePlace, shareSearch } from "./personal.js";
import { reportForm } from "./reports.js";
import { priceChart, rateButton } from "./savings.js";
import { options, selection, trip } from "./state.js";
import { action, glyph, line, links, make, withIcon } from "./ui.js";

function details(r, index) {
  const d = make("div", undefined, "extra");
  d.id = "detail-" + index;
  const info = r.details;
  const meter = r.kind === "street_meter";
  d.append(make("h3","Parking details"));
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
    line(d, "Access note", info.access_note);
  }
  if (meter) line(d,"Hours",info.hours);
  line(d, "Address", r.address);
  if (r.badges.length) line(d,"Ranking",r.badges.join(" · "));
  if (r.comparison?.difference_cad>0) {
    const ref=r.comparison;
    const where=ref.reference_address ? " at "+short(ref.reference_address) : "";
    line(d,"Compared with the shortest walk",ref.reference_walk_minutes+" min"+where+" · "+shortMoney(ref.reference_cost)+" total.");
  } else if (timeSavedAgainstCheapest(r)) {
    const cheap=trip.data.recommendations.Cheapest;
    line(d,"Compared with the cheapest spot",cheap.walk_minutes+" min at "+short(cheap.address)+" · "+shortMoney(cheap.total)+" total.");
  }
  if (r.open_24h) line(d,"Access","Listed 24/7");
  if (r.private_site) line(d,"Site","Public parking listed at a privately held property. Ownership of individual spaces is unconfirmed.");
  if (r.capacity_reported) line(d,"Capacity",r.capacity_reported+" spaces in total. Current vacancies are unknown.");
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
  d.append(make("h3","Restrictions & verification"));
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
    const when = clock(r.later.arrive_at)+(r.later.arrival.slice(0,10)!==trip.data.arrival.slice(0,10)?" next day":"");
    const price = r.later.estimated_total_cad ? money(r.later.estimated_total_cad) + " total" : "no meter fee where permitted";
    const delay = r.later.wait_minutes <= 60 ? " (wait " + r.later.wait_minutes + " min)" : "";
    d.append(rateButton("Arrive at " + when + delay + " for " + price,
      r.later.arrival, r.id));
  }
  d.append(make("h3","Directions"));
  line(d, "From pin", distanceLabel(r.drive_m)+" mapped drive · "+distanceLabel(r.straight_line_m)+" straight line");
  if (r.driver_m!=null) line(d,"From your location",distanceLabel(r.driver_m)+" mapped drive");
  line(d, "To " + short(trip.data.destination.label), walkLabel(r));
  links(d, ["Walking directions", r.walk.directions_url], ["Parking pin", r.map_url], ["Rates", r.source_url]);
  const tools=make("div",undefined,"actions");
  tools.append(withIcon(action("Share",shareSearch),"share"),withIcon(action("Report",()=>reportForm(r)),"flag"));
  d.append(tools);
  return d;
}
function timeSavedAgainstCheapest(r) {
  const cheap=trip.data.recommendations.Cheapest;
  if (!r.badges.includes("Best Value") || !cheap || cheap.walk_minutes==null ||
      r.walk.minutes==null || !canCompare(r)) return "";
  const extra=(Math.round(r.estimated_total_cad*100)-Math.round(cheap.total*100))/100;
  const saved=cheap.walk_minutes-r.walk.minutes;
  return extra>0 && saved>0 ? saved+" min closer · "+shortMoney(extra)+" more than cheapest" : "";
}
function rowItem(r, i, selectRow, directions) {
  const item = make("article", undefined, "spot " + r.status);
  if (r.budget_pick) {
    item.classList.add("budget-pick");
    if (!options()[i-1]?.budget_pick) {
      const head=make("div",undefined,"budget-heading");
      const count=options().filter(o=>o.budget_pick).length;
      head.append(make("h3",count===1?"Budget pick":"Budget picks"),
        make("span","Lowest "+(count===1?"price":"prices")+" outside the top "+(i+trip.data.offset)));
      item.append(head);
    }
  }
  const title=short(r.address).split(" · ").pop();
  const btn=action("",()=>selectRow(i),"select");
  const heading=make("span",undefined,"spot-heading");
  const rank=make("span",String(trip.data.offset+i+1),"rank");
  rank.setAttribute("aria-label","Rank "+rank.textContent);
  heading.append(rank);
  const award=r.badges.find(b=>b===({value:"Best Value",nearest:"Closest",cheapest:"Cheapest"})[trip.data.sort]) || r.badges[0];
  const privateLots=trip.data.filters.type==="private";
  if (award || r.status==="waived" || r.private_site) {
    const tag=make("span",award || (r.status==="waived"?"No meter fee":"Private site"),"badge");
    if(award==="Best Value")tag.classList.add("value");
    heading.append(tag);
    if (privateLots) {
      for (const label of ["Best Value","Cheapest"]) {
        if (label!==award && r.badges.includes(label))
          heading.append(make("span",label,label==="Best Value"?"badge value":"badge"));
      }
    }
  }
  const price=make("span",money(r.estimated_total_cad),"price");
  if (Number.isFinite(r.estimated_total_cad)) {
    price.append(make("small",r.tax_extra?"est. + tax":"est. total","extra-charge"));
  }
  const location=make("span",undefined,"location");
  const meta=make("span",undefined,"meta");
  const kind=r.status==="waived"?"No meter fee":r.kind==="street_meter"?"Street meter":
    r.station_id?"Park station":r.parking_type==="parkade"?"Parkade":r.private_site?"Private lot":"Parking lot";
  const walk=make("span",walkLabel(r),"walk");
  walk.prepend(glyph("walk"));meta.append(walk);
  if(trip.data.sort==="drive")meta.append(make("span",km(r.driving_km)+" drive"));
  else if(!r.walk.path)meta.append(make("span",km(r.distance_km)+" away"));
  meta.append(make("span",kind));
  if (privateLots) {
    const capacity=r.capacity_reported ? r.capacity_reported+" spaces total" : "";
    const lot=[r.operator,r.lot_number && "Lot "+r.lot_number].filter(Boolean).join(" ");
    const facility=[lot,capacity].filter(Boolean).join(" · ");
    if (facility) location.append(make("span",facility,"lot-size"));
  }
  btn.append(heading,make("strong",title,"address"),price,meta,location);
  const best=trip.data.recommendations["Best Value"];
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
  if (!heading.querySelector(".badge")) item.classList.add("standard");
  const warnings=[];
  if(r.status==="confirm")warnings.push("Confirm price before parking");
  if(r.limited_access)warnings.push("Limited access");
  else if(r.needs_check && !r.tax_extra)warnings.push("Check access or fees");
  if(r.event_sensitive)warnings.push("Check event rates");
  if(warnings.length) {
    const warning=make("span",warnings.join(" · "),"caution");
    warning.prepend(glyph("warning"));
    location.append(warning);
  }
  if (r.discount) {
    const saved = r.savings_cad > 0 ? " · "+shortMoney(r.savings_cad)+" off included" : "";
    const label = r.discount.includes(",") ? "Price caps applied" : r.discount;
    location.append(make("span", label + saved, "saving"));
  }
  const save=withIcon(action("",()=>savePlace(r),"bookmark"),"bookmark");
  save.setAttribute("aria-label","Save "+title);
  // Assemble the long charge breakdown and comparison chart on demand.
  const more=make("div",undefined,"extra");
  more.id="detail-"+i;more.hidden=true;
  const commands=make("div",undefined,"row-actions");
  const choose=fn=>{ if(selection.active!==i)selectRow(i); fn(r); };
  const detailButton=action("Details",()=>selectRow(i,true),"link expand");
  detailButton.setAttribute("aria-controls",more.id);
  detailButton.setAttribute("aria-expanded","false");
  detailButton.setAttribute("aria-label","Details for "+title);
  commands.append(withIcon(action("Get directions",()=>choose(directions),"primary"),"navigation"),
    detailButton,action("Park here",()=>choose(beginParking),"park"));
  item.append(btn,save,commands,more);
  return item;
}
function eventLine(parent, e) {
  line(parent,e.name,e.venue+" · "+distanceLabel(e.distance_m)+" away · "+e.start.replace("T"," ")+
    (e.end?" to "+e.end.replace("T"," "):" · end unknown")+". Demand and rates may change.");
  links(parent,["Source · updated "+e.updated.slice(0,10),e.source]);
}

export { details, eventLine, rowItem };
