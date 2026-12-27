"use strict";
// Local map uses the same projection as tools/build_city.py. All routing is server-side.
let heatMode = false, manualView = false, heatHits=[];
const colours = {low:"#087358", free:"#087358", mid:"#a35a06", high:"#bc4036", unknown:"#596765"};
const routePath = r => showDrive ? r?.driver_path || r?.road_path : r?.walk?.path;
$("heat").onclick=()=>{
  heatMode=!heatMode;
  $("heat").setAttribute("aria-pressed",String(heatMode));
  $("heat").lastChild.textContent=heatMode?"Show markers":"Price map";
  if (heatMode && !data?.heat?.length) message("No comparable prices here. Try a wider search.");
  fit();
};
function drawHeat(){
  // Colour observed cells by their median price band. Never accumulate opacity.
  const cells=new Map(), size=Math.min(52,Math.max(9,scale*70));
  for (const [lat,lng,price,band,,id] of data?.heat||[]) {
    const [x,y]=xy(lat,lng);
    const key=[Math.floor(x*scale/size),Math.floor(y*scale/size)].join(",");
    if (!cells.has(key)) cells.set(key,[]);
    cells.get(key).push({x,y,price,band,id});
  }
  for (const samples of cells.values()) {
    const mid=samples.sort((a,b)=>a.price-b.price)[Math.floor(samples.length/2)];
    const [x,y]=screen([mid.x,mid.y]);
    heatHits.push({id:mid.id,x,y,r:size*.43});
    ctx.globalAlpha=.72;
    circle(x,y,size*.43,colours[mid.band],"white",1);
    ctx.globalAlpha=1;
    if (size>=48) textAt("$"+mid.price,x,y,"bold 10px Arial","#fff");
  }
}
const canvas = $("map"),
  ctx = canvas.getContext("2d");
const xy = (lat, lon) => [(lon + 123.16) * 72740, (49.316 - lat) * 111220];
const ll = (x, y) => ({
  latitude: 49.316 - y / 111220,
  longitude: x / 72740 - 123.16,
});
let W = 1,
  H = 1,
  scale = 0.4,
  center = xy(49.282, -123.12),
  pin = null,
  paths,
  labels,
  markers = [],
  scheduled = false;
const screen = ([x, y]) => [
  W / 2 + (x - center[0]) * scale,
  H / 2 + (y - center[1]) * scale,
];
const world = ([x, y]) => [
  center[0] + (x - W / 2) / scale,
  center[1] + (y - H / 2) / scale,
];
const point = (event) => {
  const r = canvas.getBoundingClientRect();
  return [event.clientX - r.left, event.clientY - r.top];
};
const gap = (a, b) => Math.hypot(a[0] - b[0], a[1] - b[1]);
function redraw() {
  if (!scheduled) {
    scheduled = true;
    requestAnimationFrame(() => {
      scheduled = false;
      draw();
    });
  }
}
function fit() {
  if (!pin || !W || !H) { draw(); return; }
  const points = [pin, ...options().map(r => xy(r.latitude, r.longitude))];
  manualView = false;
  if (heatMode && data) points.push(...data.heat.map(p=>xy(p[0],p[1])));
  if (showDrive && driver && selected()?.driver_path) points.push(xy(driver.latitude, driver.longitude));
  const path = routePath(selected());
  if (path) points.push(...path.map(p => xy(...p)));
  const xs = points.map(p => p[0]), ys = points.map(p => p[1]);
  const x1 = Math.min(...xs), x2 = Math.max(...xs), y1 = Math.min(...ys), y2 = Math.max(...ys);
  const small = H < 420 || W < 495;
  const top = mobile() ? Math.min(152,H*.38) : H < 420 ? 76 : 116;
  const bottom = mobile() ? Math.min(98,H*.25) : H < 420 ? 85 : 125;
  const side = small ? 51 : 110;
  scale = Math.max(.012, Math.min(1.22,
    (W - 2 * side) / Math.max(250, x2 - x1),
    (H - top - bottom) / Math.max(200, y2 - y1)));
  center = [(x1 + x2) / 2, (y1 + y2) / 2 + (bottom - top) / (2 * scale)];
  draw();
}
function mapBase() {
  const dark = document.documentElement.dataset.theme==="dark";
  ctx.fillStyle = dark ? "#132d3a" : "#b8dbe5";
  ctx.fillRect(0, 0, W, H);
  if (!paths) return;
  ctx.save();
  ctx.translate(W / 2, H / 2);
  ctx.scale(scale, scale);
  ctx.translate(-center[0], -center[1]);
  ctx.lineJoin = "round";
  ctx.lineCap = "round";
  const fill = (key, c) => {
    ctx.fillStyle = c;
    ctx.fill(paths[key]);
  };
  const stroke = (key, c, w) => {
    ctx.lineWidth = w / scale;
    ctx.strokeStyle = c;
    ctx.stroke(paths[key]);
  };
  fill("land", dark ? "#2b3c40" : "#f7f6f1");
  fill("blocks", dark ? "#213236" : "#e4e9e6");
  fill("parks", dark ? "#24493e" : "#b1d9b5");
  const size = Math.min(1.7, Math.max(0.38, scale));
  stroke("streets", dark ? "#405359" : "#ffffff", 7 * size);
  stroke("paths", dark ? "#36494e" : "#fcfcf7", 4 * size);
  stroke("major", dark ? "#46545b" : "#d9cbae", 12 * size);
  stroke("major", dark ? "#566163" : "#fff7d7", 10 * size);
  ctx.restore();
  const used = [];
  ctx.textAlign = "center";
  ctx.textBaseline = "middle";
  ctx.lineJoin = "round";
  for (const [a, b, angle, label, main] of labels) {
    if (!main && scale < 0.39) continue;
    const [x, y] = screen([a, b]);
    if (
      x < 12 ||
      y < 8 ||
      x > W - 12 ||
      y > H - 10 ||
      used.some(([i, j]) => Math.abs(x - i) < 93 && Math.abs(y - j) < 52)
    )
      continue;
    used.push([x, y]);
    ctx.save();
    ctx.translate(x, y);
    ctx.rotate((angle * Math.PI) / 180);
    ctx.font = (main ? "600 11px" : "10px") + " -apple-system, Arial, 'Liberation Sans', sans-serif";
    ctx.lineWidth = 3;
    ctx.strokeStyle = dark ? "#2c3c40" : main ? "#fff9e1" : "#f9fbf8";
    ctx.strokeText(label, 0, 0);
    ctx.fillStyle = dark ? "#d0dedd" : main ? "#696953" : "#697873";
    ctx.fillText(label, 0, 0);
    ctx.restore();
  }
}
function linePath(pts, color, w, dash = []) {
  ctx.beginPath();
  pts.forEach((pt, i) => {
    if (i) ctx.lineTo(...pt);
    else ctx.moveTo(...pt);
  });
  ctx.setLineDash(dash);
  ctx.lineJoin = "round";
  ctx.lineCap = "round";
  ctx.lineWidth = w;
  ctx.strokeStyle = color;
  ctx.stroke();
  ctx.setLineDash([]);
}
function circle(x, y, r, fill, stroke, width = 2) {
  ctx.beginPath();
  ctx.arc(x, y, r, 0, Math.PI * 2);
  ctx.fillStyle = fill;
  ctx.fill();
  if (stroke) {
    ctx.lineWidth = width;
    ctx.strokeStyle = stroke;
    ctx.stroke();
  }
}
function roundedBox(x, y, width, height, radius, fill, stroke) {
  ctx.save();
  ctx.fillStyle = fill;
  ctx.shadowColor = "rgba(15,51,48,.2)";
  ctx.shadowBlur = 8;
  ctx.shadowOffsetY = 2;
  ctx.beginPath();
  const l = x - width/2, t = y - height/2, r = l + width, b = t + height;
  ctx.moveTo(l + radius, t);
  ctx.arcTo(r, t, r, b, radius);
  ctx.arcTo(r, b, l, b, radius);
  ctx.arcTo(l, b, l, t, radius);
  ctx.arcTo(l, t, r, t, radius);
  ctx.closePath();
  ctx.fill();
  ctx.shadowColor = "transparent";
  if (stroke) {ctx.lineWidth = 1.5; ctx.strokeStyle = stroke; ctx.stroke();}
  ctx.restore();
}
function textAt(text, x, y, style, color) {
  ctx.font = style;
  ctx.textAlign = "center";
  ctx.textBaseline = "middle";
  ctx.fillStyle = color;
  ctx.fillText(text, x, y + .5);
}
function occupied() {
  const frame = canvas.getBoundingClientRect();
  return [$("mapnote"), $("route"), document.querySelector(".map-tools"), document.querySelector(".zoom"), ...(mobile()?[$("filters")]:[])].filter(n => !n.hidden)
    .map(n => n.getBoundingClientRect()).map(r => ({
      x: r.left - frame.left + r.width / 2, y: r.top - frame.top + r.height / 2, w: r.width, h: r.height,
    }));
}
function labelPosition(point, w, h, blocks, activeLabel) {
  // Offset crowded labels only. Stems keep the true parking pin visible.
  const [px, py] = point;
  if (px < -4 || py < -4 || px > W + 4 || py > H + 4) return null;
  let best, minimum = Infinity;
  for (let i = 0; i <= 84; i++) {
    const ring = Math.ceil(i / 12), angle = i * Math.PI / 6;
    const x = Math.min(W - w/2 - 6, Math.max(w/2 + 6, px + ring * 22 * Math.cos(angle)));
    const y = Math.min(H - h/2 - 19, Math.max(h/2 + 6, py + ring * 22 * Math.sin(angle)));
    const overlap = blocks.reduce((sum, b) =>
      sum + Math.max(0, (w+b.w)/2 + 6 - Math.abs(x-b.x)) *
            Math.max(0, (h+b.h)/2 + 6 - Math.abs(y-b.y)), 0);
    const penalty = 1000 * overlap + Math.hypot(x - px, y - py);
    if (penalty < minimum) {minimum = penalty; best = [x,y];}
    if (minimum < 1000 && i % 12 === 0 && i > 0) break;
    if (penalty === 0) break;
  }
  if (minimum>=1000 && !activeLabel) return null;
  blocks.push({x: best[0], y: best[1], w, h});
  return best;
}
function draw() {
  mapBase();
  markers = []; heatHits = [];
  if (!pin && session) {
    const pt=screen(xy(session.latitude,session.longitude));
    circle(...pt,13,"#2458a1","#fff",2);
    textAt("C",...pt,"bold 14px Arial","white");
  }
  if (!pin) return;
  const origin = screen(pin), [ox, oy] = origin;
  const r = selected();
  if (heatMode) drawHeat();
  if (r && showDrive && routePath(r)?.length) {
    const end = screen(xy(r.latitude, r.longitude));
    const track = routePath(r).map(p => screen(xy(...p)));
    const start = r.driver_path && driver ? screen(xy(driver.latitude,driver.longitude)) : origin;
    if (start!==origin) circle(...start,7,"#226bc4","white");
    linePath([start, track[0]], "#526963", 2, [3,5]);
    linePath([track[track.length - 1], end], "#526963", 2, [3,5]);
    linePath(track, "#fff", 8);
    linePath(track, "#226bc4", 4.5);
  }
  if (r && !showDrive && r.walk?.path) {
    const parking = screen(xy(r.latitude, r.longitude));
    const route = r.walk.path.map(p => screen(xy(...p)));
    for (const gap of [[parking, route[0]], [route[route.length-1], origin]]) {
      linePath(gap, "#fff", 5);
      linePath(gap, "#147968", 3, [2, 5]);
    }
    linePath(route, "#fff", 8);
    linePath(route, "#087665", 4.5);
  }
  const small = H < 420 || W < 495;
  const font = "bold 13px -apple-system, BlinkMacSystemFont, Arial, 'Liberation Sans', sans-serif";
  const blocks = occupied();
  if (session) {const [x,y]=screen(xy(session.latitude,session.longitude));blocks.push({x,y,w:34,h:34});}
  blocks.push({x: ox, y: oy-18, w: 39, h: 48});
  let title = data?.destination.label || "Destination";
  if (title.length > 32) title = title.slice(0,30).trimEnd() + "…";
  ctx.font = font;
  const titleWidth = Math.ceil(ctx.measureText(title).width + 24);
  // Preserve space around the destination even with several nearby meters.
  const titleX = Math.min(W - titleWidth / 2 - 8, Math.max(titleWidth / 2 + 8, ox));
  // A destination label should never cover the exact parking coordinate.
  const closeToTitle = options().some(v => {
    const [x,y] = screen(xy(v.latitude, v.longitude));
    return Math.abs(titleX - x) < titleWidth/2 + 18 && Math.abs(oy - 62 - y) < 27;
  });
  const titleY = closeToTitle ? oy + 25 : oy - 62;
  const showTitle = !small && ox > 0 && ox < W && titleY > 21 && titleY < H - 66 &&
    !blocks.some(b => Math.abs(titleX-b.x)<(titleWidth+b.w)/2 && Math.abs(titleY-b.y)<(30+b.h)/2);
  if (showTitle) blocks.push({x:titleX, y:titleY, w:titleWidth, h:30});
  const order = options().map((v,i) => i).sort((a,b) => Number(b===active) - Number(a===active));
  for (const i of order) {
    if (heatMode && i!==active) continue;
    const item = options()[i], pt = screen(xy(item.latitude, item.longitude));
    const text = item.status === "confirm" ? "?" : money(item.estimated_total_cad);
    ctx.font = font;
    const w = Math.ceil(ctx.measureText(text).width) + (small?17:44);
    const label = labelPosition(pt, w, small ? 31 : 36, blocks, i===active);
    if (label) markers.push({pt, label, i, w, text});
    else if (pt[0]>0 && pt[0]<W && pt[1]>0 && pt[1]<H) {
      circle(...pt,5,colours[item.colour],"white");
      markers.push({pt,label:pt,i,w:16,dot:true});
    }
  }
  for (const {pt, label} of markers) {
    if (gap(pt, label) < 6) continue;
    linePath([pt,label], "#497b73", 1.5);
    circle(...pt, 3.5, "#087665", "white", 1.4);
  }
  for (const {label:[x,y], i, w, text,dot} of [...markers].reverse()) {
    if (dot) continue;
    const fill = i===active ? "#1c2d30" : colours[options()[i].colour];
    roundedBox(x,y,w,small?31:36,18,fill,"#fff");
    if (!small) {
      circle(x-w/2+18, y, 12, "#ffffff");
      textAt(String(data.offset+i+1), x-w/2+18,y,"bold 11px Arial",fill);
    }
    textAt(text, x+(small?0:12), y, font, "#fff");
  }
  if (showTitle) {
    roundedBox(titleX, titleY, titleWidth, 30, 9, "#fff");
    textAt(title, titleX, titleY, font, "#263e3b");
  }
  ctx.save();
  ctx.translate(ox, oy);
  ctx.beginPath();
  ctx.moveTo(0, 0);
  ctx.bezierCurveTo(-3, -7, -16, -16, -16, -26);
  ctx.arc(0, -26, 16, Math.PI, 2 * Math.PI);
  ctx.bezierCurveTo(16, -16, 3, -7, 0, 0);
  ctx.fillStyle = "#ed593a";
  ctx.fill();
  ctx.strokeStyle = "#fff";
  ctx.lineWidth = 2.5;
  ctx.stroke();
  circle(0, -26, 6, "#fff");
  ctx.restore();
  if (session) {
    const pt=screen(xy(session.latitude,session.longitude));
    circle(...pt,13,"#2458a1","#fff",2);
    textAt("C",...pt,"bold 14px Arial","white");
  }
}
function zoomBy(factor, p = [W / 2, H / 2]) {
  manualView=true;
  const before = world(p);
  scale = Math.min(5, Math.max(0.012, scale * factor));
  const after = world(p);
  center = center.map((c, i) => c + before[i] - after[i]);
  redraw();
}
$("plus").onclick = () => zoomBy(1.5);
$("minus").onclick = () => zoomBy(1 / 1.5);
$("focus").onclick = fit;
canvas.onwheel = (e) => {
  e.preventDefault();
  zoomBy(Math.exp(-Math.sign(e.deltaY) * 0.22), point(e));
};
let gesture;
canvas.onpointerdown = (e) => {
  if (gesture || !e.isPrimary || e.button !== 0 || !paths) return;
  canvas.setPointerCapture(e.pointerId);
  const p = point(e),
    base = pin && screen(pin);
  const drag = base && gap([base[0], base[1] - 18], p) < 27;
  gesture = {
    id: e.pointerId,
    drag,
    p,
    center,
    base,
    original: pin,
    moved: false,
  };
};
canvas.onpointermove = (e) => {
  const g = gesture;
  if (!g || g.id !== e.pointerId) return;
  const p = point(e);
  if (!g.moved && gap(g.p, p) < 5) return;
  g.moved = true;
  if (g.drag && (data || list.hasAttribute("aria-busy"))) {
    ++searchNumber; controller?.abort(); clearResults(); $("go").disabled=false;list.removeAttribute("aria-busy");
  }
  if (!g.drag) manualView=true;
  if (g.drag) pin = world(g.base.map((v, i) => v + p[i] - g.p[i]));
  else center = g.center.map((v, i) => v - (p[i] - g.p[i]) / scale);
  redraw();
};
canvas.onpointercancel = (e) => {
  if (gesture?.id === e.pointerId) {
    pin = gesture.original;
    if (gesture.drag && gesture.moved) search();
    gesture = null;
    draw();
  }
};
canvas.onpointerup = (e) => {
  const g = gesture;
  if (!g || g.id !== e.pointerId) return;
  gesture = null;
  if (!g.moved) {
    if (g.drag) return;
    const marker = markers.find(m => Math.abs(m.label[0]-g.p[0]) <= m.w/2 && Math.abs(m.label[1]-g.p[1]) <= 18);
    if (marker) {
      selectRow(marker.i, false, true);
      return;
    }
    const heatHit=heatHits.find(h=>gap([h.x,h.y],g.p)<=h.r);
    if (heatMode && heatHit) {
      $("heat").click();
      search(0,heatHit.id);
      return;
    }
    pin = world(g.p);
  } else if (!g.drag) return;
  manualView=false; privatePin=false; userSearched=true;
  where = ll(...pin);
  chosenLabel = "";
  address.value = "";
  address.placeholder = "Dropped pin";
  search();
};
new ResizeObserver(() => {
  W = canvas.clientWidth;
  H = canvas.clientHeight;
  const dpr = window.devicePixelRatio || 1;
  canvas.width = Math.round(W * dpr);
  canvas.height = Math.round(H * dpr);
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  if (manualView) redraw(); else fit();
}).observe(canvas);

canvas.tabIndex=0;
canvas.onkeydown=e=>{
  const steps={ArrowLeft:[-1,0],ArrowRight:[1,0],ArrowDown:[0,1],ArrowUp:[0,-1]};
  if (Object.hasOwn(steps,e.key)) {
    e.preventDefault();
    manualView=true;
    center=center.map((n,i)=>n+steps[e.key][i]*60/scale);
    redraw();
  } else if (e.key==="+"||e.key==="-") {
    e.preventDefault(); zoomBy(e.key==="+"?1.5:1/1.5);
  } else if (e.key==="Home") {
    e.preventDefault(); fit();
  }
};
