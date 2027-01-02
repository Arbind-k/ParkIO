const $ = id => document.getElementById(id);
const address = $("address"), list = $("list"), cards = $("cards");
const statusLine = $("status"), suggestions = $("suggestions");
const notes = $("notes"), tips = $("tips"), timing = $("timing");
const mobile = () => matchMedia("(max-width: 820px), (max-height: 540px)").matches;
const results=$("results");
const make = (tag, text, cls) => {
  const node = document.createElement(tag);
  if (text !== undefined) node.textContent = text;
  if (cls) node.className = cls;
  return node;
};
// A small, local outline set. Only static paths are passed to the SVG renderer.
const symbols = {
  search:"M18 10.5a7.5 7.5 0 1 1-15 0 7.5 7.5 0 0 1 15 0ZM16 16l5 5",
  pin:"M20 10c0 5-8 12-8 12S4 15 4 10a8 8 0 0 1 16 0ZM15 10a3 3 0 1 1-6 0 3 3 0 0 1 6 0Z",
  bookmark:"M5 5a2 2 0 0 1 2-2h10a2 2 0 0 1 2 2v16l-7-4.5L5 21Z",
  car:"M4 11l2-6h12l2 6M2 9l2 2h16l2-2M4 11l-1 2v6h18v-6l-1-2M5 19v2m14-2v2M6 15h2m8 0h2",
  dots:"M5 11a1 1 0 1 0 0 2 1 1 0 0 0 0-2m7 0a1 1 0 1 0 0 2 1 1 0 0 0 0-2m7 0a1 1 0 1 0 0 2 1 1 0 0 0 0-2",
  settings:"M10 2h4l.7 2.5 2.2 1.2 2.4-.6 2 3.6-1.8 1.9v2.8l1.8 1.9-2 3.6-2.4-.6-2.2 1.2L14 22h-4l-.7-2.5-2.2-1.2-2.4.6-2-3.6 1.8-1.9v-2.8L2.7 8.7l2-3.6 2.4.6 2.2-1.2ZM15.4 12a3.4 3.4 0 1 0-6.8 0 3.4 3.4 0 0 0 6.8 0Z",
  arrow:"M4 12h16m-7-7 7 7-7 7", x:"M6 6l12 12M18 6 6 18", plus:"M5 12h14M12 5v14", minus:"M5 12h14",
  share:"M12 15V3M7 8l5-5 5 5M6 11H4v10h16V11h-2",
  calendar:"M5 5h14a2 2 0 0 1 2 2v12a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V7a2 2 0 0 1 2-2ZM7 3v4m10-4v4M3 10h18M7 14h1m3 0h1m3 0h1m-9 3h1m3 0h1",
  clock:"M21 12a9 9 0 1 1-18 0 9 9 0 0 1 18 0ZM12 7v5l3 2",
  layers:"M2 7l10-5 10 5-10 5ZM2 12l10 5 10-5M2 17l10 5 10-5",
  map:"M3 5l6-2 6 2 6-2v16l-6 2-6-2-6 2ZM9 3v16m6-14v16",
  sidebar:"M5 4h14q2 0 2 2v12q0 2-2 2H5q-2 0-2-2V6q0-2 2-2ZM10 4v16m6-11-3 3 3 3",
  target:"M20 12a8 8 0 1 1-16 0 8 8 0 0 1 16 0ZM12 1v4m0 14v4M1 12h4m14 0h4M14 12a2 2 0 1 1-4 0 2 2 0 0 1 4 0Z",
  locate:"M3 10 21 3l-7 18-3-8Z", navigation:"M3 10 21 3l-7 18-3-8Z",
  fit:"M4 9V4h5m6 0h5v5m0 6v5h-5M9 20H4v-5", info:"M22 12a10 10 0 1 1-20 0 10 10 0 0 1 20 0ZM12 11v5m0-9v.2",
  sliders:"M3 7h3m4 0h11M3 17h11m4 0h3M10 7a2 2 0 1 1-4 0 2 2 0 0 1 4 0Zm8 10a2 2 0 1 1-4 0 2 2 0 0 1 4 0Z",
  sort:"M7 20V4L3 8m4-4 4 4m6-4v16l-4-4m4 4 4-4",
  down:"m6 9 6 6 6-6",up:"m6 15 6-6 6 6",right:"m9 6 6 6-6 6",
  walk:"M15 4a1.7 1.7 0 1 1-3.4 0A1.7 1.7 0 0 1 15 4ZM5 12l2-4 5-1 4 5 4 1M12 7l-2 7 5 3 1 5M10 14l-2 5-4 2",
  warning:"M10.5 4a1.7 1.7 0 0 1 3 0l9 15a1.7 1.7 0 0 1-1.5 2H3a1.7 1.7 0 0 1-1.5-2ZM12 9v5m0 3v.1",
  ticket:"M3 5h18v5a2 2 0 0 0 0 4v5H3v-5a2 2 0 0 0 0-4ZM14 5v3m0 3v2m0 3v3",
  parking:"M6 3h12a3 3 0 0 1 3 3v12a3 3 0 0 1-3 3H6a3 3 0 0 1-3-3V6a3 3 0 0 1 3-3ZM10 17V7h3a3 3 0 0 1 0 6h-3",
  meter:"M5 13V9a7 7 0 0 1 14 0v4a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2ZM8 9a4 4 0 0 1 8 0m-4 2 2-3m-2 7v7m-3 0h6",
  chat:"M5 4h14q2 0 2 2v10q0 2-2 2h-9l-6 4v-4q-1 0-1-2V6q0-2 2-2ZM8 9h8m-8 4h5",
  trash:"M3 6h18M9 6V3h6v3M6 6l1 15h10l1-15M10 10v7m4-7v7",
  check:"m5 12 4 4L19 6", flag:"M5 22V4q3-3 7-1t8 0v11q-4 2-8 0t-7 1",
  sign:"M12 2v20M3 5h15l3 3-3 3H3ZM21 14H6l-3 3 3 3h15Z"
};
function glyph(name) {
  const svg=document.createElementNS("http://www.w3.org/2000/svg","svg");
  svg.setAttribute("viewBox","0 0 24 24");
  svg.setAttribute("aria-hidden","true");
  svg.setAttribute("class","icon");
  const path=document.createElementNS(svg.namespaceURI,"path");
  path.setAttribute("d",symbols[name]);
  svg.append(path);
  return svg;
}
function withIcon(button,name) {
  button.prepend(glyph(name));
  return button;
}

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
const action = (label, run, cls = "link") => {
  const button = make("button", label, cls);
  button.type = "button";
  button.onclick = run;
  return button;
};
function message(text) {
  $("alert").querySelector("span").textContent = text;
  $("alert").hidden = false;
}
function panel(title) {
  $("panel-title").textContent = title;
  const content = $("panel-content");
  content.replaceChildren();
  if (!$("panel").open) $("panel").showModal();
  $("panel").scrollTop = 0;
  $("panel-title").tabIndex=-1;
  $("panel-title").focus({preventScroll:true});
  return content;
}
function field(parent,label,id,value="",type="text",max=100) {
  const l=make("label",label), input=make("input");
  input.type=type; input.id=id; input.value=value??""; input.maxLength=max;
  l.append(input); parent.append(l); return input;
}

function initUI() {
  document.querySelectorAll("[data-icon]").forEach(el=>el.prepend(glyph(el.dataset.icon)));
  $("alert").querySelector("button").onclick = () => { $("alert").hidden = true; };
  const logo=document.querySelector(".brand svg").cloneNode(true);
  logo.classList.add("mobile-brand");
  document.querySelector(".searchbox").prepend(logo);
  $("go").append(glyph("search"));
  $("info").onclick = () => $("about").showModal();
}

export {
  $, action, address, cards, field, glyph, initUI, line, links, list, make, message,
  mobile, notes, panel, results, statusLine, suggestions, timing, tips, withIcon,
};
