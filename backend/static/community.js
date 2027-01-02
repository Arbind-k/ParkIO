import {
  clock, distanceLabel, eventRate, short, shortAddress, shortMoney, timeRange, walkLabel,
} from "./format.js";
import { reportForm, reviewReports } from "./reports.js";
import { sheet, sheetLevel } from "./sheet.js";
import { options, selected, selection, trip } from "./state.js";
import {
  $, action, cards, glyph, line, links, list, make, mobile, notes, results, statusLine,
  timing, tips, withIcon,
} from "./ui.js";

let search, selectRow;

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
    a.setAttribute("aria-label",label+". Walking directions to "+short(trip.data.destination.label));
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
  for (const t of trip.data.tips || []) {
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
  const best=Math.max(0,...(trip.data.reddit || []).map(t=>priceDifference(t) ?? 0));
  tips.replaceChildren(glyph("chat"),document.createTextNode("Community tips"));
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
  selection.showDrive=false;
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
  for (const t of trip.data.reddit || []) {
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
    if ((q?.event_sensitive || trip.data.event_parking) && !/event/i.test(t.review||""))
      card.append(make("p","Check the event rate before parking.","tip-caution"));
    tipFooter(card,t);
  }
}
function showNotes(community = !!trip.data.reddit?.length) {
  notes.replaceChildren();
  if (trip.data.reddit?.length && trip.data.tips?.length) {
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
    const reportsOnly=trip.data.tips.every(t=>t.type==="report");
    intro.append(make("strong",reportsOnly?"Nearby reports":"Offers & rates nearby"),
      make("small",(reportsOnly?"Check the signs. ":"Check who qualifies. ")+
        "Walking times are to "+short(trip.data.destination.label)+"."));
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
  const type=trip.data.filters.type;
  const unit=type==="private"?"lot":type==="street"?"meter":"result";
  const heading=open ? "Tips" : trip.data.total+" "+unit+(trip.data.total===1?"":"s");
  $("stats").textContent=heading;
  $("jumps").replaceChildren();
  if (deals.length) {
    const jump=action(deals.length+(deals.length===1?" budget pick":" budget picks")+"",()=>{
      if (mobile()) sheet(2);
      const row=cards.querySelector(".budget-pick");
      list.scrollTop=row.offsetTop;
      row.querySelector(".select").focus({preventScroll:true});
    },"budget-jump");
    $("jumps").append(withIcon(jump,"ticket"));
  } else if (!open && type==="private" && trip.data.priced) {
    const byPrice=trip.data.sort==="cheapest";
    const label=byPrice?"Best Value":"Cheapest";
    const button=action(label,()=>{
      $("sort").value=byPrice?"value":"cheapest";
      search();
    },"lot-sort");
    const pick=trip.data.recommendations[label];
    button.title="Sort private lots by "+label+(pick?" · "+shortMoney(pick.total):"");
    $("jumps").append(withIcon(button,byPrice?"sort":"ticket"));
  } else if (!open && options().length) {
    const stay=make("span",timeRange(trip.data.arrival,trip.data.departure),"stay-time");
    stay.prepend(glyph("clock"));
    $("jumps").append(stay);
  }
  $("summary").textContent=!open && type==="private" ? heading+" at private sites, sorted by "+$("sort").selectedOptions[0].textContent : heading;
}
let communityReturn=null;
function setPanel(open, restore = true) {
  if (open) {
    communityReturn={results:trip.data,scroll:list.scrollTop,level:sheetLevel()};
    if (mobile()) sheet(2);
  }
  tips.setAttribute("aria-expanded", String(open));
  tips.replaceChildren(glyph(open?"map":"chat"),document.createTextNode(open?"Back to parking":"Community tips"));
  results.classList.toggle("community",open);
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
    const back=restore && communityReturn?.results===trip.data ? communityReturn : null;
    if (back && mobile() && sheetLevel()===2) sheet(back.level);
    list.scrollTop=back?.scroll ?? 0;
    communityReturn=null;
  }
}

function initCommunity(handlers) {
  ({ search, selectRow } = handlers);
  tips.onclick=()=>{if (trip.data) setPanel(notes.hidden);};
}

export { compareTip, initCommunity, setPanel, updateHeading };
