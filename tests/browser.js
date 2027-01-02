// Run in a disposable browser profile on the local ParkIO page. The test
// creates a favourite, a session, and a dark theme preference on that origin.
(async function checkParkIO() {
  const node = selector => document.querySelector(selector);
  const click = selector => node(selector).click();
  const text = selector => node(selector)?.textContent || "";
  const delay = ms => new Promise(resolve => setTimeout(resolve, ms));
  const field = (selector, value, event = "input") => {
    node(selector).value = value;
    node(selector).dispatchEvent(new Event(event, {bubbles: true}));
  };
  const ready = () => !node("#list").hasAttribute("aria-busy") && !!node("#cards .select");
  const count = () => document.querySelectorAll("#cards .select").length;
  const storage = key => JSON.parse(localStorage.getItem("parkio:v1:" + key));
  const passed = [];
  const errors = [];
  const fetchOriginal = window.fetch;
  const onError = event => errors.push(event.message || String(event.reason));
  const check = (ok, name) => {
    if (!ok) throw new Error(name);
    passed.push(name);
  };
  async function waitUntil(condition, label) {
    for (let n = 0; n < 200; n++) {
      if (condition()) return;
      await delay(50);
    }
    throw new Error("Timed out waiting for " + label);
  }
  function submit(place) {
    field("#address", place);
    node("#filters").requestSubmit();
  }
  window.addEventListener("error", onError);
  window.addEventListener("unhandledrejection", onError);
  try {
    await waitUntil(ready, "initial results");
    const previous = sessionStorage.getItem("parkio-browser-checks");
    if (previous) {
      sessionStorage.removeItem("parkio-browser-checks");
      passed.push(...JSON.parse(previous));
      check(document.documentElement.dataset.theme === "dark", "dark theme restored");
      click("#session");
      check(!!node("#countdown") && text("#panel-content").includes("QA note"), "session restored");
      node("#panel").close();
      click("#saved");
      check(text("#panel-content").includes("QA parking"), "favourite restored");
      node("#panel").close();
      check(errors.length === 0, "no errors during restore");
      return {passed};
    }
    if (Object.keys(localStorage).some(key => key.startsWith("parkio:v1:"))) {
      throw new Error("Use a fresh test origin or disposable profile.");
    }
    check(count() > 0 && node("#map").width > 1, "startup");
    node("#arrival").value = "2027-01-15T18:00";
    submit("Rogers Arena");
    await waitUntil(ready, "fixture");
    check(count() === 10 && text("#stats") === "235 results", "planner response");
    const mobile = matchMedia("(max-width: 820px), (max-height: 540px)").matches;
    if (mobile) {
      click("#down");
      check(document.body.dataset.sheet === "0" && !!node("#peek button"), "collapsed mobile sheet");
      click("#up");
      check(document.body.dataset.sheet === "1", "restore mobile sheet");
    }
    click("#cards > :nth-child(2) .expand");
    check(node("#cards > :nth-child(2) .select").getAttribute("aria-pressed") === "true"
      && text("#map-address").includes("600 block"), "card selection and details");
    click("#route-toggle");
    check(text("#map-distance").includes("drive from pin"), "drive route");
    click("#route-toggle");
    check(text("#map-distance").includes("walk"), "walk route");

    const image = () => node("#map").toDataURL();
    await delay(700);
    const before = image();
    click("#plus");
    await delay(600);
    const zoomed = image();
    check(zoomed !== before, "zoom");
    node("#map").dispatchEvent(new KeyboardEvent("keydown", {key: "ArrowLeft"}));
    await delay(300);
    check(image() !== zoomed, "keyboard pan");
    click("#heat");
    await delay(450);
    check(node("#heat").getAttribute("aria-pressed") === "true" && node("#price-layer").checked, "heat layer");
    click("#heat");
    click("#focus");
    click("#tips");
    check(!node("#notes").hidden && node("#cards").hidden, "community panel");
    click("#tips");
    click("#pager .primary");
    await waitUntil(() => count() === 20, "second page");
    check(document.activeElement === node("#cards > :nth-child(11) .select"), "pagination focus");

    click("#more");
    field("#budget", "2");
    field("#bound", "max");
    click("#custom .primary");
    await waitUntil(ready, "filtered results");
    check(count() === 1 && text("#stats") === "1 result", "inclusive budget filter");
    click("#applied .clear");
    await waitUntil(ready, "cleared filters");
    check(count() === 10, "clear filters");
    click("#timing .ways");
    click(".save-date");
    click("#time-plus");
    field("#time-minute", "17", "change");
    await waitUntil(() => !node("#time-apply").disabled && !!node("#time-quote strong"), "custom time quote");
    check(node("#arrival").value.endsWith("18:00") && text("#time-preview").includes("6:17"), "time preview");
    click("#time-apply");
    await waitUntil(ready, "time change");
    check(node("#arrival").value.endsWith("18:17"), "apply time");
    click("#timing .undo-deal");
    await waitUntil(ready, "undo");
    check(node("#arrival").value.endsWith("18:00"), "undo time");
    click("#share");
    check(node("#share-url").value.includes("spot=i1888"), "share selected parking");
    node("#panel").close();

    // Deliberately let the old request finish, even if a browser would abort it.
    let release, pending, settled = false, aborted = false;
    const gate = new Promise(resolve => { release = resolve; });
    window.fetch = async (url, opts) => {
      if (url === "/api/search" && JSON.parse(opts.body).address === "BC Place") {
        pending = opts.signal;
        const old = await fetchOriginal(url, {...opts, signal: undefined});
        await gate;
        aborted = pending.aborted;
        settled = true;
        return old;
      }
      return fetchOriginal(url, opts);
    };
    submit("BC Place");
    await waitUntil(() => !!pending, "first request");
    submit("Rogers Arena");
    await waitUntil(ready, "second request");
    release();
    await waitUntil(() => settled, "late response");
    await delay(200);
    check(aborted && text("#stats") === "235 results" && node("#address").value === "Rogers Arena",
      "aborted and out-of-order replies");
    window.fetch = fetchOriginal;
    field("#address", "Rog");
    await waitUntil(() => !node("#suggestions").hidden && !!node("#suggestions .suggestion"), "suggestions");
    node("#address").dispatchEvent(new KeyboardEvent("keydown", {key:"ArrowDown", bubbles:true}));
    check(document.activeElement === node("#suggestions .suggestion"), "suggestion keyboard focus");
    document.activeElement.dispatchEvent(new KeyboardEvent("keydown", {key:"Escape", bubbles:true}));
    check(node("#suggestions").hidden, "escape suggestions");
    submit("Rogers Arena");
    await waitUntil(ready, "restored fixture");

    click("#tools");
    const sign = [...document.querySelectorAll("#panel button.tool")].find(
      button => button.textContent.includes("Check a parking sign")
    );
    sign.click();
    field("#sign-text", "NO PARKING DAILY 4 PM - 8 PM");
    click("#panel-content .primary");
    check(text("#panel-content [role=status]").includes("Posted restriction detected"), "manual sign check");
    node("#panel").close();
    click("#cards .expand");
    const report = [...document.querySelectorAll("#cards .extra button")].find(
      button => button.textContent === "Report"
    );
    report.click();
    field("#report-detail", "Test only");
    click("#panel-content .primary");
    check(storage("reports")[0].status === "unverified" && text("#panel-content").includes("Test only"),
      "local report stays unverified");
    node("#panel").close();
    click("#cards .bookmark");
    field("#place-name", "QA parking");
    click("#panel-content .primary");
    check(storage("favourites")[0].parking === "i1888" && text("#panel-content").includes("QA parking"), "saved place");
    node("#panel").close();
    click("#cards .park");
    await waitUntil(() => !!node("#session-note"), "current quote");
    field("#session-note", "QA note");
    click("#panel-content form button[type=submit]");
    check(!!node("#countdown") && storage("session").note === "QA note", "parking timer");
    node("#panel").close();
    click("#settings");
    field("#theme", "dark", "change");
    check(storage("theme") === "dark" && document.documentElement.dataset.theme === "dark", "saved dark theme");
    node("#preferences").close();
    check(errors.length === 0, "no uncaught browser errors");
    sessionStorage.setItem("parkio-browser-checks", JSON.stringify(passed));
    location.reload();
    return null;
  } catch (error) {
    return {passed, error: String(error), stack: error.stack, errors};
  } finally {
    window.fetch = fetchOriginal;
    window.removeEventListener("error", onError);
    window.removeEventListener("unhandledrejection", onError);
  }
})().then(result => {
  if (!result) return;
  const summary = document.createElement("dialog");
  summary.id = "browser-result";
  summary.dataset.status = result.error ? "failed" : "passed";
  const title = document.createElement("h2");
  title.textContent = result.error ? "Failed · " + result.error : result.passed.length + " browser checks passed";
  const details = document.createElement("pre");
  details.textContent = [...result.passed, result.stack, ...(result.errors || [])].filter(Boolean).join("\n");
  summary.append(title, details);
  document.body.append(summary);
  summary.showModal();
});
