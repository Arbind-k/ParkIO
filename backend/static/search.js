import { beginResults, cancelResults, request } from "./api.js";
import { chips, rankingInput } from "./controls.js";
import {
  acceptDestination, beginPinPreview, clearPinPreview, currentPin, ll, mapHint, redraw,
} from "./map.js";
import { recordRecent } from "./personal.js";
import { clearResults, render } from "./results.js";
import { sheet, sheetLevel, updatePeek } from "./sheet.js";
import { trip } from "./state.js";
import { choices, closeSuggestions, quickPicks } from "./suggestions.js";
import { editTime, syncTrip } from "./time.js";
import { $, action, address, list, mobile, statusLine } from "./ui.js";

function setBusy(busy) {
  $("go").disabled = busy;
  if (busy) list.setAttribute("aria-busy", "true");
  else list.removeAttribute("aria-busy");
}

function checkArrival() {
  if ($("filters").checkValidity()) return true;
  ++trip.revision;
  cancelResults();
  setBusy(false);
  clearResults();
  statusLine.textContent = "Choose a valid Vancouver arrival during 2026 or 2027.";
  if (!$("arrival").validity.valid) editTime();
  else $("filters").reportValidity();
  return false;
}

function destinationFor(text, dropped) {
  if (dropped) {
    // This coordinate is provisional until the server accepts the search.
    redraw();
    return ll(...dropped);
  }
  if (text && text !== trip.chosenLabel) {
    trip.privatePin = false;
    trip.where = {address: text};
    trip.chosenLabel = "";
  } else if (!text) {
    const pin = currentPin();
    if (!pin) return null;
    trip.where = pin;
    trip.chosenLabel = "";
  }
  return trip.where;
}

function plannerInput(destination, offset, focus) {
  return {
    view: "planner",
    ...destination,
    offset,
    focus,
    filters: {...trip.filters},
    ...rankingInput(),
    ...(trip.driver ? {driver: trip.driver} : {}),
    arrival: $("arrival").value,
    duration_minutes: Number($("duration").value),
    radius_km: Number($("radius").value),
    event: $("event").checked ? "event" : "unknown",
    sort: $("sort").value,
  };
}

function showPending(input, dropped) {
  const labels = {drive: "Max drive", walk: "Max walk"};
  $("radius-label").textContent = labels[input.sort] || "Radius";
  if (!dropped || !trip.data) {
    clearResults();
    statusLine.textContent = "Finding parking…";
  }
  setBusy(true);
  updatePeek();
}

function acceptResult(result, input, attempt) {
  trip.data = result;
  trip.lastInput = input;
  if (attempt.dropped) {
    trip.where = {latitude: input.latitude, longitude: input.longitude};
    trip.userSearched = true;
    trip.privatePin = false;
    trip.chosenLabel = "";
    address.value = "";
  }
  mapHint("");
  const dest = result.destination;
  acceptDestination(dest, attempt.camera, attempt.dropped);
  if (attempt.dropped || attempt.text === address.value.trim()) {
    if (trip.where.address) {
      address.value = dest.label;
      trip.chosenLabel = dest.label;
    }
    address.placeholder = dest.source === "pin" ? dest.label : "Where are you going?";
  }
  $("mapnote").hidden = true;
  syncTrip();
  $("clear").hidden = !address.value;
  render(input.focus);
  if (!trip.privatePin && trip.userSearched) recordRecent(dest);
  if (mobile() && sheetLevel() === 0 && !attempt.dropped) sheet(1);
}

function showFailure(error, attempt) {
  const offline = error.name === "TypeError";
  if (attempt.dropped && trip.data) {
    mapHint(offline ? "Couldn’t reach ParkIO. Your pin is unchanged." : error.message);
    return;
  }
  if (mobile() && !sheetLevel()) sheet(1);
  clearResults();
  statusLine.className = "error";
  statusLine.textContent = offline ? "Local server unreachable. Check that ParkIO is running." : error.message;
  statusLine.append(action("Retry", () => search()));
  if (trip.driver) {
    statusLine.append(action("Remove driving origin", () => {
      trip.driver = null;
      search();
    }));
  }
  statusLine.append(action("Search again", () => {
    address.focus();
    address.select();
  }));
  $("mapnote").textContent = "Tap the map to set your destination";
  $("mapnote").hidden = false;
  if (error.choices?.length && attempt.text === address.value.trim()) choices(error.choices);
}

async function search(offset = 0, focus = "", dropped = null, undo = null) {
  syncTrip();
  chips();
  trip.previousTime = undo;
  if (!checkArrival()) return;

  const attempt = {
    revision: ++trip.revision,
    camera: beginPinPreview(dropped),
    text: address.value.trim(),
    dropped,
  };
  const signal = beginResults();
  closeSuggestions();
  if (mobile() && document.activeElement === address) address.blur();
  const destination = destinationFor(attempt.text, dropped);
  if (!destination) {
    setBusy(false);
    address.focus();
    quickPicks();
    return;
  }

  const input = plannerInput(destination, offset, focus);
  showPending(input, dropped);
  try {
    const result = await request("/api/search", input, signal);
    if (attempt.revision === trip.revision) acceptResult(result, input, attempt);
  } catch (error) {
    if (attempt.revision === trip.revision && error.name !== "AbortError") showFailure(error, attempt);
  } finally {
    if (attempt.revision === trip.revision) {
      setBusy(false);
      clearPinPreview();
    }
  }
}

function submitSearch(event) {
  event.preventDefault();
  trip.userSearched = true;
  search();
}

function initSearch() {
  $("filters").onsubmit = submitSearch;
  for (const id of ["arrival", "duration", "radius", "event", "sort"]) {
    $(id).onchange = () => search();
  }
}

export { initSearch, search };
