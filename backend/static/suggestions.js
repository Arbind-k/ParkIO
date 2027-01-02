import { cancelResults, request } from "./api.js";
import { short } from "./format.js";
import { clearPinPreview } from "./map.js";
import { favourites, recentPlaces, reusePlace, validPoint } from "./personal.js";
import { trip } from "./state.js";
import { $, action, address, list, make, message, statusLine, suggestions, withIcon } from "./ui.js";

let search;

let suggestNumber = 0, debounce, suggestionController;
function closeSuggestions() {
  ++suggestNumber;
  suggestionController?.abort();
  clearTimeout(debounce);
  suggestions.hidden=true;
  address.setAttribute("aria-expanded","false");
  address.removeAttribute("aria-busy");
  $("clear").hidden=!address.value;
}
function choices(items,quick=false) {
  suggestions.replaceChildren();
  function add(name,detail,icon,run){
    const btn=withIcon(action("",run,"suggestion"),icon);
    const text=make("span",name);
    text.append(make("small",detail));
    btn.append(text);
    btn.setAttribute("role","option");
    btn.setAttribute("aria-selected","false");
    btn.onfocus=()=>btn.setAttribute("aria-selected","true");
    btn.onblur=()=>btn.setAttribute("aria-selected","false");
    suggestions.append(btn);
  }
  if (quick) add("Use my location","Set as destination","locate",()=>{closeSuggestions();$("locate").click();});
  for (const item of items || []) {
    const duplicate=items.some(o=>o!==item && o.label===item.label);
    const category=item.group || ({landmark:"Landmark",address:"Address",intersection:"Intersection"})[item.source] || "Destination";
    const support=duplicate && validPoint(item) ? item.latitude.toFixed(5)+", "+item.longitude.toFixed(5)
      : item.nearby_address || "Vancouver, BC";
    add(short(item.label),category+" · "+support,item.icon || "pin",()=>{
      closeSuggestions();
      if(item.group==="Saved" || item.group==="Recent") {reusePlace(item);return;}
      trip.privatePin=false; trip.userSearched=true;
      const asPin=item.pin || duplicate || item.label.includes(" · ");
      trip.where=asPin ? {latitude:item.latitude,longitude:item.longitude}:{address:item.label};
      address.value=trip.chosenLabel=item.label;
      search();
    });
  }
  if (!suggestions.childElementCount) {
    const empty=make("p","No local matches. Try another address or drop a pin downtown.");
    empty.setAttribute("role","status");
    suggestions.append(empty);
  }
  suggestions.hidden=false;
  address.setAttribute("aria-expanded","true");
  address.removeAttribute("aria-busy");
}
function quickPicks() {
  const places=[...favourites().slice(0,3).map(p=>({...p,group:"Saved",icon:"bookmark"})),
    ...recentPlaces().map(p=>({...p,group:"Recent",icon:"clock"}))];
  choices([...places,...["Rogers Arena","BC Place","Canada Place","Orpheum Theatre","Queen Elizabeth Theatre"]
    .filter(label=>!places.some(p=>p.label===label)).map(label=>({label,group:"Landmark"}))].slice(0,8),true);
}

function onDestinationInput() {
  clearPinPreview(true);
  closeSuggestions();
  ++trip.revision;
  cancelResults();
  $("go").disabled = false;
  list.removeAttribute("aria-busy");
  if (!trip.data) statusLine.textContent="Choose a destination to search.";
  const q = address.value.trim(), seq = suggestNumber;
  if (!q) { address.placeholder="Where are you going?";return quickPicks(); }
  if (q.length < 2) return;
  address.setAttribute("aria-busy","true");
  debounce = setTimeout(() => suggest(q, seq), 140);
}

async function suggest(query, revision) {
  suggestionController = new AbortController();
  try {
    const path = "/api/suggest?q=" + encodeURIComponent(query);
    const body = await request(path, null, suggestionController.signal);
    if (revision === suggestNumber) choices(body.suggestions);
  } catch {
    if (revision !== suggestNumber) return;
    closeSuggestions();
    message("Suggestions unavailable. Submit an address to retry.");
  }
}

function onDestinationFocus() {
  if (!address.value.trim() || address.value === trip.chosenLabel) {
    address.select();
    quickPicks();
  }
}

function initSuggestions(onSearch) {
  search = onSearch;
  $("clear").onclick=()=>{
    address.value="";
    address.focus();
    address.dispatchEvent(new Event("input"));
  };
  address.onfocus = onDestinationFocus;
  address.oninput = onDestinationInput;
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
}

export { choices, closeSuggestions, initSuggestions, quickPicks };
