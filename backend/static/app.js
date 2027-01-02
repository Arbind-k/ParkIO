import { request } from "./api.js";
import { initCommunity, setPanel } from "./community.js";
import { initFilters } from "./controls.js";
import { setZoneOffsets } from "./format.js";
import { initMap, loadMap, redraw, reducedMotion } from "./map.js";
import { initPersonal, restoreShare, session } from "./personal.js";
import { initResults } from "./results.js";
import { initSearch, search } from "./search.js";
import { directions, initSelection, selectRow } from "./selection.js";
import { initSheet, sheet, sheetLevel } from "./sheet.js";
import { selected, selection, trip } from "./state.js";
import { store } from "./storage.js";
import { initSuggestions } from "./suggestions.js";
import { initTime } from "./time.js";
import { initTools, setCapabilities } from "./tools.js";
import { $, action, address, initUI, statusLine } from "./ui.js";

const systemTheme = matchMedia("(prefers-color-scheme: dark)");

function restyle() {
  const choice = $("theme").value;
  const preferred = systemTheme.matches ? "dark" : "light";
  const theme = choice === "system" ? preferred : choice;
  const root = document.documentElement;
  if (root.dataset.theme !== theme) {
    // Switch foregrounds and backgrounds together, including nested surfaces.
    root.classList.add("theme-change");
    root.dataset.theme = theme;
    requestAnimationFrame(() => requestAnimationFrame(() => root.classList.remove("theme-change")));
    if (!reducedMotion.matches) {
      document.body.animate([{opacity: .94}, {opacity: 1}], {duration: 130});
    }
  }
  redraw();
}

function saveTheme() {
  store.set("theme", $("theme").value);
  restyle();
}

async function start() {
  $("mapnote").hidden = false;
  try {
    const [meta, map] = await Promise.all([request("/api/health"), request("/api/map")]);
    setZoneOffsets(meta.vancouver_offsets);
    setCapabilities(meta);
    $("arrival").value = meta.default_arrival;
    $("snapshot").textContent = "Latest source check in this snapshot · " + meta.data_date + ".";
    loadMap(map);
    $("mapnote").hidden = true;
    if (!trip.revision) {
      address.value = trip.where.address;
      restoreShare();
    }
    await search(0, trip.pendingFocus);
  } catch {
    $("mapnote").textContent = "Map unavailable";
    statusLine.textContent = "Could not load ParkIO. Check the local server and retry.";
    statusLine.append(action("Retry", start));
  }
}

initUI();
initMap({
  getRoute: () => ({option: selected(), drive: selection.showDrive}),
  getSession: () => session,
  search,
  selectRow,
  sheet,
  sheetLevel,
});
initFilters(search);
initSheet({selectRow, directions, setPanel});
initTime(search);
initCommunity({search, selectRow});
initSelection();
initResults(search);
initSearch();
initSuggestions(search);
initPersonal(search);
initTools();

$("theme").value = store.get("theme", "system", value => ["dark", "light", "system"].includes(value));
systemTheme.addEventListener("change", restyle);
$("theme").onchange = saveTheme;
restyle();
start();
