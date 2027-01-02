import { beginResults, request } from "./api.js";
import { eventLine, rowItem } from "./cards.js";
import { setPanel, updateHeading } from "./community.js";
import { clearFilters, preferences, walkPreference } from "./controls.js";
import { shortMoney } from "./format.js";
import { redraw, revealFocus } from "./map.js";
import { syncSaved } from "./personal.js";
import { directions, selectRow } from "./selection.js";
import { options, selected, selection, trip } from "./state.js";
import {
  $, action, cards, line, list, make, message, notes, results, statusLine, timing, tips,
} from "./ui.js";

let search;

function initResults(onSearch) {
  search = onSearch;
}

function render(focus) {
  selection.active = 0;
  selection.expanded = -1;
  selection.showDrive = trip.data.sort === "drive";
  tips.hidden = !trip.data.tips?.length && !trip.data.reddit?.length;
  // Keep shortcuts available even when there are no meters or tips nearby.
  $("bar").hidden = false;
  const type = trip.data.filters.type;
  $("lot-note").hidden = type !== "private" || !options().length;
  $("all-lots").hidden = type !== "private";
  statusLine.textContent = "";
  if (!options().length) {
    const reason = type === "private" ? "No private lots match this stay." :
      trip.filters.budget === 0 ? "No supported $0 stays." : "No matching parking.";
    statusLine.textContent = type === "street" ?
      "No street meters match this stay. Choose Private lots below or adjust your filters." :
      reason + " Try a different time, budget or distance.";
    if (!$("applied").hidden) statusLine.append(action("Clear all",clearFilters));
    statusLine.append(action("Change distance",()=>$("more").click()));
  }
  plannerContext();
  cards.before(timing);
  cards.textContent = "";
  cards.append(...options().map((row, i) => rowItem(row, i, selectRow, directions)));
  syncSaved();
  const waived = options().some(r => r.status === "waived");
  const uncertain = options().some(r => r.status === "confirm");
  $("fine").textContent = "Walks are approximate. " + (waived ? "No meter fee only where parking is permitted. Check the signs."
    : uncertain ? "Prices need confirmation. These locations are ordered by distance."
    : "Estimated totals in CAD. Check signs and event rates. No live availability.");
  if (!trip.data.reddit?.length) {
    const place = trip.data.destination.source === "landmark" ? trip.data.destination.label : "downtown Vancouver";
    const a = make("a", "Search community posts");
    a.href = "https://www.reddit.com/r/askvan/search/?" + new URLSearchParams({
      q: "cheap free parking " + place, restrict_sr: "on", sort: "relevance",
    });
    a.target = "_blank";
    a.rel = "noopener noreferrer";
    $("fine").append(" ", a);
  }
  $("elapsed").textContent = "Calculated in " + trip.data.calculation_ms.toFixed(2) + " ms.";
  $("elapsed").hidden = true;
  setPanel(false);
  const match=options().findIndex(o=>o.id===focus);
  selectRow(Math.max(0,match),false,false,true);
  if (match>0) list.scrollTop=cards.children[match].offsetTop;
  if (selected() && (match >= 0 || type === "private")) revealFocus(selected());
  if (focus && match<0) message("That parking option is no longer in this search. Showing current matches.");
}

function clearResults() {
  trip.data = null;
  $("stats").textContent="Parking";
  notes.hidden=true;
  results.classList.remove("community");
  $("peek").replaceChildren();
  $("picks").replaceChildren(); $("context").replaceChildren(); $("pager").hidden=true;
  cards.before(timing);
  cards.textContent = "";
  notes.textContent = "";
  $("bar").hidden = timing.hidden = $("route").hidden = true;
  $("lot-note").hidden = $("all-lots").hidden = true;
  $("elapsed").hidden = $("fine").hidden = true;
  statusLine.hidden = false;
  statusLine.className = "";
  $("summary").textContent="";
  $("search-counts").hidden=true;
  list.scrollTop = 0;
  redraw();
}
function plannerContext() {
  const context=$("context"), picks=$("picks"), pager=$("pager");
  context.replaceChildren(); picks.replaceChildren(); pager.replaceChildren();
  for (const e of trip.data.events) eventLine(context,e);
  if (trip.data.options.length && trip.data.options.every(o=>o.walk.minutes==null))
    line(context,"Walk unavailable.","Try a pin near a specific gate or street.");
  if (trip.driver) line(context,"Drive distance","From your location. The drive radius still starts at the pin.");
  if (preferences.profile==="driving" && !trip.driver) line(context,"Driving origin needed.","Set it in Filters. Only cost and walk are scored.");
  const awards=new Map();
  for(const [title, pick] of Object.entries(trip.data.recommendations)) {
    if (!awards.has(pick.id)) awards.set(pick.id,{...pick,labels:[]});
    awards.get(pick.id).labels.push(title);
  }
  $("search-counts").hidden=!trip.data.total;
  $("search-counts").textContent=trip.data.priced+" of "+trip.data.total+" parking options have a price estimate.";
  const n=trip.data.value_policy?.minutes_per_dollar;
  $("value-info").textContent=n ?
    walkPreference(n)+" Adjust this under Filters. Your parking price stays the same." :
    "Best Value uses your selected preferences. "+Object.entries(trip.data.weights).filter(([,w])=>w>0)
      .map(([k,w])=>Math.round(w*100)+"% "+({cost:"stay cost",walk:"walking time",drive:"drive distance",availability:"availability"})[k]).join(" · ");
  for (const a of awards.values()) {
    if (!options().some(o=>o.id===a.id)) picks.append(action(a.labels[0]+" · "+shortMoney(a.total)+
      (a.walk_minutes==null?"":" · "+a.walk_minutes+" min"),
      ()=>search(0,a.id),"chip"));
  }
  const size=trip.data.page_size || 10;
  if (trip.data.offset) pager.append(action("Previous",()=>search(Math.max(0,trip.data.offset-size))));
  if (trip.data.offset+options().length<trip.data.total)
    pager.append(action("Show more",loadMore,"primary"));
  if (options().length>size) pager.append(action("Back to top",()=>{
    list.scrollTop=0;
    cards.querySelector(".select")?.focus({preventScroll:true});
  }));
}
async function loadMore(e) {
  if (!trip.data || !trip.lastInput || !notes.hidden || list.hasAttribute("aria-busy")) return;
  const before=trip.data, number=trip.revision, button=e.currentTarget;
  const count=options().length, offset=trip.data.offset+count;
  const input={...trip.lastInput,offset,focus:""};
  button.disabled=true; button.textContent="Loading…";
  // Typing in the destination box can cancel the previous request while its results remain visible.
  const signal = beginResults();
  try {
    const next=await request("/api/search",input,signal);
    if (before!==trip.data || number!==trip.revision) return;
    if (next.offset!==offset || !next.options.length || next.total!==trip.data.total) {
      message("Parking results have changed. Search again for current options.");
      return;
    }
    const fragment=document.createDocumentFragment();
    next.options.forEach((r,i)=>{
      const row=rowItem(r, count + i, selectRow, directions);
      row.querySelector(".select").setAttribute("aria-pressed","false");
      row.querySelector(".expand").setAttribute("aria-expanded","false");
      fragment.append(row);
    });
    trip.data.options.push(...next.options);
    cards.append(fragment);
    syncSaved();
    const scroll=list.scrollTop;
    plannerContext();
    updateHeading(!notes.hidden);
    $("pager").hidden=!notes.hidden||!$("pager").childElementCount;
    list.scrollTop=scroll;
    if (notes.hidden) cards.children[count].querySelector(".select").focus({preventScroll:true});
    redraw();
  } catch (err) {
    if (before===trip.data && number===trip.revision && err.name!=="AbortError") message("Couldn’t load more parking. Try again.");
  } finally {
    button.disabled=false; button.textContent="Show more";
  }
}

export { clearResults, initResults, render };
