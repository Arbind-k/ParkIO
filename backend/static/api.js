function request(path, body, signal) {
  return fetchJSON(path, body ? {
    method: "POST", headers: {"Content-Type": "application/json"},
    body: JSON.stringify(body), signal,
  } : {signal});
}
async function fetchJSON(path, {signal, ...options} = {}) {
  // Stop a stalled request without cancelling the next search or page.
  const local = new AbortController();
  const cancel = () => local.abort();
  if (signal?.aborted) cancel();
  else signal?.addEventListener("abort", cancel, {once:true});
  const deadline = setTimeout(cancel, 15000);
  try {
    const response = await fetch(path, {...options, signal:local.signal});
    const result = await response.json();
    if (!response.ok) throw Object.assign(new Error(result.error || "Search unavailable."), {
      choices: result.suggestions,
    });
    return result;
  } catch (err) {
    if (local.signal.aborted && !signal?.aborted) {
      throw new Error("ParkIO took too long to respond. Check the local server and try again.");
    }
    // WebKit can report JSON parse failures as a DOMException named SyntaxError.
    if (err.name === "SyntaxError") throw new Error("Couldn’t read the server response. Please try again.");
    throw err;
  } finally {
    clearTimeout(deadline);
    signal?.removeEventListener("abort", cancel);
  }
}

// Paging shares the search cancellation slot. Autocomplete and time previews
// use independent controllers, so typing cannot cancel an unrelated preview.
let resultsController;
function cancelResults() {
  resultsController?.abort();
}

function beginResults() {
  cancelResults();
  resultsController = new AbortController();
  return resultsController.signal;
}

export { beginResults, cancelResults, fetchJSON, request };
