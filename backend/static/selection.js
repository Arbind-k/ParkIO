import { details } from "./cards.js";
import { compareTip, setPanel } from "./community.js";
import { distanceLabel, external, routeDistance, short, shortAddress, walkLabel } from "./format.js";
import { fit, highlightOption, showSelection } from "./map.js";
import { showTiming } from "./savings.js";
import { sheet, sheetLevel, updatePeek } from "./sheet.js";
import { options, selected, selection, trip } from "./state.js";
import { $, action, cards, glyph, line, links, list, make, mobile, notes, panel, timing } from "./ui.js";

function selectRow(index, toggle = false, fromMap = false, initial = false) {
  const changed = selection.active!==index;
  if (fromMap && !notes.hidden) setPanel(false);
  selection.active = index;
  if (!initial && selected() && (changed || fromMap)) {
    highlightOption(selected());
  }
  selection.expanded = fromMap || (toggle && index !== selection.expanded) ? index : -1;
  if (fromMap && mobile() && !sheetLevel()) sheet(1);
  if (fromMap && document.body.classList.contains("collapsed")) $("collapse").click();
  const detail=cards.children[selection.expanded]?.querySelector(".extra");
  if (detail && !detail.childElementCount) detail.replaceWith(details(options()[selection.expanded],selection.expanded));
  [...cards.children].forEach((el, i) => {
    el.classList.toggle("active", i === selection.active);
    el.querySelector(".select").setAttribute("aria-pressed", String(i === selection.active));
    el.querySelector(".expand").setAttribute("aria-expanded", String(i === selection.expanded));
    el.querySelector(".extra").hidden = i !== selection.expanded;
    el.querySelector(".expand").textContent=i===selection.expanded?"Less":"Details";
  });
  const row = cards.children[index];
  // Keep the time offer next to its price, even when the selected spot
  // moves to a different rank after a time change.
  if (row) row.querySelector(".row-actions").after(timing);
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
  showSelection(selected(), changed, fromMap, initial);
}
function updateRoute() {
  const r = selected();
  updatePeek();
  $("route").hidden = !r;
  if (!r) return;
  $("map-address").textContent = shortAddress(r);
  $("map-distance").textContent=routeDistance(r, selection.showDrive);
  $("directions").href = r.walk.directions_url;
  $("directions").setAttribute("aria-label", "Walking directions from " + shortAddress(r) + " to " + trip.data.destination.label);
  $("route-toggle").disabled = !r.road_path?.length;
  $("route-toggle").textContent = selection.showDrive ? (r.walk.path ? "Walk" : "Hide drive") : "Drive";
  $("route-toggle").prepend(glyph(selection.showDrive?"walk":"car"));
  $("route-toggle").setAttribute("aria-pressed", String(selection.showDrive));
}
function directions(r) {
  if(!r)return;
  const content=panel("Directions");
  line(content,"Parking",shortAddress(r));
  line(content,"",walkLabel(r)+(r.driver_m!=null?" · "+distanceLabel(r.driver_m)+" drive from your location":
    r.road_path?.length?" · "+distanceLabel(r.drive_m)+" drive from pin":""));
  line(content,"Entrance",r.details.entrance);
  line(content,"","Dotted ends are estimated connections. Confirm the entrance, street side and gate hours.");
  const choose=drive=>{
    $("panel").close(); selection.showDrive=drive;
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
  line(content,"Walk from parking","To "+short(trip.data.destination.label));
  links(content,...external(trip.data.destination,"walking",r));
  line(content,"","External links send route endpoints to the selected provider.");
}

function initSelection() {
  $("route-toggle").onclick = () => { selection.showDrive = !selection.showDrive; updateRoute(); fit(); };
  $("nav-open").onclick=()=>directions(selected());
}

export { directions, initSelection, selectRow };
