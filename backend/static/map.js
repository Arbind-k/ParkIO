"use strict";
// Local map uses the same projection as tools/build_city.py. All routing is server-side.
let heatMode = false, manualView = false, heatHits=[];
const colours = {low:"#007855", free:"#007855", mid:"#a65b08", high:"#bf403b", unknown:"#626f80"};
const markerColour=r=>r.needs_check || r.status==="confirm"?colours.unknown:colours[r.colour];
const routePath = r => showDrive ? r?.driver_path || r?.road_path : r?.walk?.path;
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
// Projected land coordinates use exactly the same units as the rendered paths.
// build_city emits a closed M/L/Z polygon. Retain its edges for smooth sliding
// along the shore instead of jumping to a bounding rectangle or a street.
const landTest = document.createElement("canvas").getContext("2d");
const reducedMotion = matchMedia("(prefers-reduced-motion: reduce)");
let shore = [], extent = [4600, 5300], motion = null, pinPreview = null, mapNotice;
let viewRevision = 0, heatView = null, layerSheet = null;
function loadMap(map) {
  paths = Object.fromEntries(Object.entries(map.paths).map(([k,v]) => [k, new Path2D(v)]));
  labels = map.labels;
  setSurroundings(map.surroundings);
  shore = [];
  const coastline=new Path2D();
  const xs = [], ys = [];
  for (const ring of map.paths.land.split("M").slice(1)) {
    const values = ring.match(/-?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?/g)?.map(Number) || [];
    // Round long polygon corners for paint only. Pin validation always
    // uses the original, unsmoothed service-area path.
    const ringPoints=[];
    for (let i=0; i+1<values.length; i+=2) {
      const x=values[i], y=values[i+1], next=(i+2)%values.length;
      const dx=values[next]-x, dy=values[next+1]-y, len=dx*dx+dy*dy;
      xs.push(x); ys.push(y);
      if (len) {shore.push({x,y,dx,dy,len});ringPoints.push([x,y]);}
    }
    if (ringPoints.length>=3) {
      ringPoints.forEach((pt,i)=>{
        const count=ringPoints.length;
        const blend=other=>{
          const part=Math.min(.25,52/gap(pt,other));
          return pt.map((v,j)=>v+(other[j]-v)*part);
        };
        const entry=blend(ringPoints[(i-1+count)%count]),exit=blend(ringPoints[(i+1)%count]);
        if (!i) coastline.moveTo(...entry); else coastline.lineTo(...entry);
        coastline.quadraticCurveTo(...pt,...exit);
      });
      coastline.closePath();
    }
  }
  paths.coast=shore.length?coastline:paths.land;
  if (shore.length) extent = [Math.max(...xs)-Math.min(...xs), Math.max(...ys)-Math.min(...ys)];
  draw();
}
function overLand(p) {
  return !!paths && landTest.isPointInPath(paths.land, p[0], p[1]);
}
function onLand(p) {
  if (!shore.length || overLand(p)) return p;
  let nearest = center, best = Infinity;
  for (const {x,y,dx,dy,len} of shore) {
    const t = Math.max(0, Math.min(1, ((p[0]-x)*dx + (p[1]-y)*dy)/len));
    const a=x+t*dx, b=y+t*dy, d=(p[0]-a)**2 + (p[1]-b)**2;
    if (d<best) { best=d; nearest=[a,b]; }
  }
  // Avoid subpixel differences between the canvas path and the JS projection.
  for (let i=0; i<16; i++) {
    const angle=i*Math.PI/8, q=[nearest[0]+0.5*Math.cos(angle),nearest[1]+0.5*Math.sin(angle)];
    if (overLand(q)) return q;
  }
  return overLand(nearest) ? nearest : center;
}
function mapHint(text) {
  clearTimeout(mapNotice);
  const el = $("map-hint");
  el.textContent = text; el.hidden = !text;
  if (text) mapNotice = setTimeout(() => { el.hidden = true; }, 3000);
}
function zoomLimit(z) {
  // One overview of the peninsula is enough. Reserve space for the sheet.
  const min = Math.min(W/extent[0], H/extent[1]) * (mobile() ? .52 : .78);
  return Math.min(5, Math.max(.012, min, z));
}
function takeControl() {
  motion = null;
  manualView = true;
  viewRevision++;
}
function redraw() {
  if (scheduled) return;
  scheduled = true;
  requestAnimationFrame(time => {
    scheduled = false;
    if (motion) {
      const {from, to, start, duration} = motion;
      const t=Math.min(1,Math.max(0,(time-start)/duration)), k=1-(1-t)**3;
      // Linear interpolation of inverse scale keeps the wheel anchor fixed.
      scale = 1/((1-k)/from.z+k/to.z);
      center = onLand(from.c.map((v,i)=>v+(to.c[i]-v)*k));
      if (t>=1) motion=null;
      else redraw();
    }
    draw();
  });
}
function camera(c,z,duration=190) {
  const to = {c:onLand(c), z:zoomLimit(z)};
  if (reducedMotion.matches || !duration || (gap(center,to.c)*scale<.5 && Math.abs(scale-to.z)<.0001)) {
    motion=null; center=to.c; scale=to.z;
  } else {
    motion={from:{c:center,z:scale},to,start:performance.now(),duration};
  }
  redraw();
}
function fit(animate=true) {
  if (!pin || W<2 || H<2 || (mobile() && H<=110)) {redraw(); return;}
  const points = [pin,...options().map(r=>xy(r.latitude,r.longitude))];
  manualView = false;
  if (heatMode && data?.heat) points.push(...data.heat.map(p=>xy(p[0],p[1])));
  if (showDrive && driver && selected()?.driver_path) points.push(xy(driver.latitude,driver.longitude));
  const path = routePath(selected());
  if (path) points.push(...path.map(p => xy(...p)));
  const xs = points.map(p => p[0]), ys = points.map(p => p[1]);
  const x1 = Math.min(...xs), x2 = Math.max(...xs), y1 = Math.min(...ys), y2 = Math.max(...ys);
  const top = mobile()? Math.min(H*.69,$("filters").getBoundingClientRect().bottom+(H<340?52:36)) : H < 420 ? 76 : 104;
  const routeTop = $("route").hidden ? H : $("route").getBoundingClientRect().top - canvas.getBoundingClientRect().top;
  const bottom = mobile()?Math.min(H*.19,50):Math.max(80, Math.min(H*.36,H-routeTop+18));
  const side = Math.min(W*.21, mobile() || W < 495 ? 64 : 96);
  let z = zoomLimit(Math.min(1.32,
    (W - 2*side) / Math.max(250,x2-x1),
    (H - top - bottom) / Math.max(180,y2-y1)));
  const desired=[(x1+x2)/2,(y1+y2)/2+(bottom-top)/(2*z)];
  const c=onLand(desired);
  // If the ideal centre falls in an inlet, keep all endpoints visible.
  if (gap(c,desired)>0.1) {
    z=Math.min(z, (W/2-side)/Math.max(1,x2-c[0],c[0]-x1),
      (H/2-top)/Math.max(1,c[1]-y1), (H/2-bottom)/Math.max(1,y2-c[1]));
  }
  camera(c,z,animate ? 220 : 0);
}
function centerPin() {
  if (!pin) return;
  takeControl();
  const reveal=mobile() && H<340 && sheetLevel()!==0;
  if (reveal) sheet(0);
  camera(pin, Math.max(.65,scale),reveal?0:190);
}
function centerCar(p) {
  takeControl();
  // Mobile Find my car changes the canvas size. Commit the camera first
  // so the resize cannot interrupt the trip to the saved coordinate.
  camera(p,1.2,mobile()?0:190);
}
function refreshView() {
  if (manualView || pointers.size) redraw();
  else fit(false);
}
function toggleHeat() {
  heatMode=!heatMode;
  $("heat").setAttribute("aria-pressed",String(heatMode));
  // Give the shaded view room on short screens, and reveal the map if
  // someone switches it on from Settings over a fully expanded list.
  if (heatMode && mobile() && (sheetLevel()===2 || H<340 || innerHeight<=540)) {
    layerSheet=sheetLevel();
    sheet(0);
  } else if (!heatMode) {
    if (mobile() && layerSheet!==null && sheetLevel()===0) sheet(layerSheet);
    layerSheet=null;
  }
  $("heat").querySelector("span").textContent=heatMode?"Show markers":"Price map";
  $("price-layer").checked=heatMode;
  parkingLayout=null;
  if (heatMode) {
    heatView={center,scale,manualView};
    if (!data?.heat?.length) mapHint("No prices to map. Try a wider search.");
    if (!manualView) fit(); else redraw();
  } else if (heatView && !manualView) {
    manualView=heatView.manualView;
    camera(heatView.center,heatView.scale);
    heatView=null;
  } else redraw();
}
$("heat").onclick=toggleHeat;
// Resolve collisions in map space, independent of the visible rectangle.
// The same street labels now slide in and out at both edges of a pan.
let streetPlan;
function streetLabels() {
  const band=Math.round(9*Math.log2(scale));
  const minor=scale>=.39;
  if (streetPlan?.band===band && streetPlan.minor===minor && streetPlan.source===labels)
    return streetPlan.visible;
  const z=2**(band/9),visible=[],grid=new Map(),byName=new Map();
  for (const l of labels) {
    const [a,b,,,main]=l;
    if (!main && !minor) continue;
    const x=a*z,y=b*z,col=Math.floor(x/96),row=Math.floor(y/54);
    const same=byName.get(l[3]) || [];
    if (same.some(p=>Math.hypot(x-p.x,y-p.y)<240)) continue;
    let conflict=false;
    for (let i=col-1;i<=col+1 && !conflict;i++) {
      for(let j=row-1;j<=row+1;j++) {
        const cell=grid.get(i*65536+j);
        if (cell && Math.abs(x-cell.x)<96 && Math.abs(y-cell.y)<54) {conflict=true;break;}
      }
    }
    if (conflict) continue;
    same.push({x,y});byName.set(l[3],same);
    grid.set(col*65536+row,{x,y});
    visible.push(l);
  }
  streetPlan={source:labels,band,minor,visible};
  return visible;
}
// Neighbouring roads are only context. Make a muted, feathered background
// from the existing road network once, outside of the pan/zoom loop.
let surroundings, neighbourhood, baseCache;
function setSurroundings(lines) {
  baseCache=neighbourhood=null;
  surroundings=lines && Object.fromEntries(Object.entries(lines).map(([k,v])=>[k,new Path2D(v)]));
}
function outsideGrid(ctx,dark) {
  if (!surroundings) return;
  const left=-1300, top=2400, width=7500, height=4600;
  if (center[1]+(H/2+180)/scale<top) return;
  if (!neighbourhood || neighbourhood.dark!==dark) {
    const tile=document.createElement("canvas");
    const density=.34;
    tile.width=width*density;tile.height=height*density;
    const c=tile.getContext("2d");
    c.scale(density,density);
    c.translate(-left,-top);
    c.lineCap=c.lineJoin="round";
    const paint=(path,w,colour)=>{
      c.strokeStyle=colour;c.lineWidth=w;c.stroke(path);
    };
    const grid=new Path2D(surroundings.context);
    grid.addPath(surroundings.arterial);
    // The backdrop is intentionally diffuse. Draw its wide strokes directly
    // at the final low resolution, avoiding six full-size strokes and a readback.
    const soft=document.createElement("canvas");
    soft.width=Math.round(tile.width/12);soft.height=Math.round(tile.height/12);
    const blur=soft.getContext("2d");
    blur.scale(soft.width/width,soft.height/height);
    blur.translate(-left,-top);
    blur.lineCap=blur.lineJoin="round";
    blur.strokeStyle=dark?"#36475176":"#e4ebea88";
    for(const w of [228,160,96]) {
      blur.lineWidth=w;
      blur.stroke(grid);
    }
    c.drawImage(soft,left,top,width,height);
    paint(surroundings.context,6,dark?"#546469a0":"#ffffffb0");
    paint(surroundings.arterial,11,dark?"#758280aa":"#fffbeaee");
    c.globalCompositeOperation="destination-in";
    for (const [x,y,u,v,lo,hi] of [[left,0,left+width,0,.17,.73],[0,top,0,top+height,.15,.70]]) {
      const fade=c.createLinearGradient(x,y,u,v);
      fade.addColorStop(0,"transparent");fade.addColorStop(lo,"black");
      fade.addColorStop(hi,"black");fade.addColorStop(1,"transparent");
      c.fillStyle=fade;c.fillRect(left,top,width,height);
    }
    neighbourhood={tile,dark};
  }
  ctx.drawImage(neighbourhood.tile,left,top,width,height);
}
function bridges(ctx,dark,size) {
  if (!surroundings) return;
  // Leave the far end of Lions Gate soft where the local graph ends.
  const tint=colour=>{
    const fade=ctx.createLinearGradient(0,-840,0,-130);
    fade.addColorStop(0,colour+"00");fade.addColorStop(1,colour);
    return fade;
  };
  ctx.save();
  for (const [path,weight] of [[surroundings.approach,10],[surroundings.crossing,11]]) {
    ctx.strokeStyle=tint(dark?"#34464b":"#aeb6a6");
    ctx.lineWidth=(weight+3)*size/scale;
    ctx.stroke(path);
    ctx.strokeStyle=tint(dark?"#627071":"#fff8e5");
    ctx.lineWidth=weight*size/scale;
    ctx.stroke(path);
  }
  ctx.restore();
}
// Draw the static streets once with extra space on each side. A normal drag
// then copies one bitmap and repaints only the route and interactive markers.
function mapBase() {
  const dark=document.documentElement.dataset.theme==="dark", dpr=window.devicePixelRatio||1;
  const pad=Math.round(Math.min(180,Math.max(72,W*.18)));
  const width=Math.ceil((W+pad*2)*dpr),height=Math.ceil((H+pad*2)*dpr);
  if (!paths || motion || pointers.size>1 || safariPinch ||
      width*height>9000000 || performance.now()-lastZoomAt<110) {
    paintMap(ctx,dark,0);
    return;
  }
  const key=[W,H,dpr,dark,scale].join("/");
  const [dx,dy]=baseCache?.key===key?baseCache.center.map((v,i)=>(v-center[i])*scale):[Infinity,Infinity];
  if (Math.abs(dx)<pad-1 && Math.abs(dy)<pad-1) {
    ctx.drawImage(baseCache.tile,dx-pad,dy-pad,width/dpr,height/dpr);
    return;
  }
  const tile=baseCache?.tile || document.createElement("canvas");
  if (tile.width!==width || tile.height!==height) {tile.width=width;tile.height=height;}
  const paint=tile.getContext("2d");
  paint.setTransform(dpr,0,0,dpr,pad*dpr,pad*dpr);
  paintMap(paint,dark,pad);
  baseCache={key,tile,center:[...center]};
  ctx.drawImage(tile,-pad,-pad,width/dpr,height/dpr);
}
function paintMap(ctx,dark,pad) {
  ctx.fillStyle = dark ? "#112f42" : "#b5ddea";
  ctx.fillRect(-pad,-pad,W+2*pad+1,H+2*pad+1);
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
  outsideGrid(ctx,dark);
  stroke("coast",dark?"#28434b":"#d9e9e6",Math.max(2,scale*9));
  fill("coast", dark ? "#242f38" : "#f5f4ef");
  fill("blocks", dark ? "#1d272f" : "#e6eae9");
  fill("parks", dark ? "#1c453b" : "#badebf");
  const size = Math.min(1.7, Math.max(0.38, scale));
  stroke("streets", dark ? "#435360" : "#ffffff", 7 * size);
  stroke("paths", dark ? "#35434d" : "#fcfcf7", 4 * size);
  stroke("major", dark ? "#46545b" : "#dad4c4", 12 * size);
  stroke("major", dark ? "#596471" : "#fff9e7", 10 * size);
  bridges(ctx,dark,size);
  ctx.restore();
  ctx.textAlign = "center";
  ctx.textBaseline = "middle";
  ctx.lineJoin = "round";
  if (!$("street-labels").checked) return;
  for (const [a,b,angle,label,main] of streetLabels()) {
    const [x,y]=screen([a,b]);
    if (x < -85-pad || y < -85-pad || x > W+85+pad || y > H+85+pad) continue;
    ctx.save();
    ctx.translate(x, y);
    ctx.rotate((angle * Math.PI) / 180);
    ctx.font = (main ? "600 12px" : "11px") + " -apple-system, Arial, 'Liberation Sans', sans-serif";
    ctx.lineWidth = 3;
    ctx.strokeStyle = dark ? "#26323c" : main ? "#fff9e1" : "#f9fbf8";
    ctx.strokeText(label, 0, 0);
    ctx.fillStyle = dark ? "#d0dedd" : main ? "#555d60" : "#5b6a70";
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
  return [document.querySelector(".credits"),$("mapnote"), $("route"), document.querySelector(".map-tools"), $("legend"), document.querySelector(".zoom"), ...(mobile()?[$("filters")]:[])].filter(n => !n.hidden)
    .map(n => n.getBoundingClientRect()).filter(r=>r.width && r.height).map(r => ({
      x: r.left - frame.left + r.width / 2, y: r.top - frame.top + r.height / 2, w: r.width, h: r.height,
    }));
}
// Labels travel with their parking coordinates. Compute offsets when the
// results or viewport change, never because the user panned or tapped a pin.
let parkingLayout=null, zoomSettled, lastZoomAt=0;
function parkLabels(small,font) {
  const rows=options(), first=Math.max(0,rows.length-(data?.page_size || 10));
  const extra=active<first?active:-1;
  const key=[W,H,rows.length,extra,small,small?active:0,!!session,heatMode].join("/");
  const same=parkingLayout?.rows===rows && parkingLayout.key===key;
  const old=same?parkingLayout:null;
  const now=performance.now();
  if (same && old.z!==scale && old.seen!==scale) {
    old.seen=scale;
    lastZoomAt=now;
    clearTimeout(zoomSettled);
    zoomSettled=setTimeout(redraw,130);
  }
  if (same && (old.z===scale || now-lastZoomAt<110 || motion || pointers.size || safariPinch)) return old;
  const cutoff=small?34:40;
  // The bottom sheet covers the lowest 12 pixels of the mobile canvas.
  const floor=H-(mobile()?12:0);
  const compact=mobile() && H<355;
  const [x0,y0]=screen(pin), blocks=occupied();
  if (session) {const [x,y]=screen(xy(session.latitude,session.longitude));blocks.push({x,y,w:34,h:34});}
  blocks.push({x:x0,y:y0-18,w:39,h:48});
  let title=data?.destination.label || "Destination";
  if (title.length>32) title=title.slice(0,30).trimEnd()+"…";
  ctx.font=font;
  const width=Math.ceil(ctx.measureText(title).width+24);
  const layout={rows,key,z:scale,seen:scale,offsets:new Map(),title,width,dy:null,start:now,animating:false};
  const items=[];
  for (let i=first;i<rows.length;i++) items.push(i);
  if (extra>=0) items.unshift(extra);
  if (small && items.includes(active)) {
    items.splice(items.indexOf(active),1);
    items.unshift(active);
  }
  // Reserve every exact point before placing the first bubble. A later
  // parking coordinate can no longer disappear under an earlier price.
  const anchors=items.map(i=>screen(xy(rows[i].latitude,rows[i].longitude)));
  for (const [x,y] of anchors) blocks.push({x,y,w:14,h:14,anchor:true});
  if (!small) {
    for (const dy of [-62,26]) {
      const y=y0+dy;
      if (blocks.some(b=>Math.abs(x0-b.x)<(width+b.w)/2 && Math.abs(y-b.y)<(30+b.h)/2) ||
          items.some(i=>{
            const [a,b]=screen(xy(rows[i].latitude,rows[i].longitude));
            return Math.abs(x0-a)<width/2+18 && Math.abs(y-b)<27;
          })) continue;
      layout.dy=dy;
      blocks.push({x:x0,y,w:width,h:30});
      break;
    }
  }
  for (const i of items) {
    const item=rows[i], [px,py]=screen(xy(item.latitude,item.longitude));
    const text=item.status==="confirm"?"?":shortMoney(item.estimated_total_cad)+(item.tax_extra?"+":"");
    const w=Math.ceil(ctx.measureText(text).width)+(small?17:44);
    const prev=old?.offsets.get(i);
    let best, minimum=Infinity;
    // Prefer the same side after zoom. Keep a free circle around the true
    // anchor, then try rings of increasing radius for crowded blocks.
    const inside=px>=0 && px<W && py>=0 && py<H;
    for (let j=prev?-1:0;j<=120;j++) {
      const theta=(j-3)*Math.PI/6, vx=Math.cos(theta), vy=Math.sin(theta);
      // Prefer the bubble immediately above its point. Move only the
      // bubble when a neighbouring label, pin or map control is in the way.
      const reach=Math.min((w/2+14)/Math.abs(vx),(cutoff/2+14)/Math.abs(vy));
      const radius=reach+18*Math.floor(j/12);
      const dx=j<0?prev.dx:Math.round(radius*vx);
      const dy=j<0?prev.dy:Math.round(radius*vy);
      const x=px+dx, y=py+dy;
      const clip=inside ? Math.max(0,w/2+5-x,x+w/2+5-W)+Math.max(0,cutoff/2+5-y,y+cutoff/2+5-floor) : 0;
      let penalty=Math.hypot(dx,dy)+clip*35+(dy>0?7:0)+Math.abs(dx)*.12;
      if (j<0) penalty*=.78;
      for (const b of blocks) {
        const a=Math.max(0,(w+b.w)/2+5-Math.abs(x-b.x));
        const c=Math.max(0,(cutoff+b.h)/2+5-Math.abs(y-b.y));
        penalty+=100*a*c;
        if (b.anchor && (b.x!==px || b.y!==py)) {
          const fx=b.x-px, fy=b.y-py, t=(fx*dx+fy*dy)/(dx*dx+dy*dy);
          if (t>0 && t<1 && Math.hypot(fx-t*dx,fy-t*dy)<8) penalty+=110;
        }
      }
      if (penalty<minimum) {minimum=penalty;best={dx,dy,w,text};}
      if (j>=0 && j%12===11 && minimum<=cutoff/2+14+18*Math.ceil(j/12)) break;
    }
    // If a price would cover the search, controls, destination or another
    // pill in a short viewport, retain the exact tappable dot and card.
    if (i!==active && (minimum>145 || (compact && Math.hypot(best.dx,best.dy)>57))) continue;
    blocks.push({x:px+best.dx,y:py+best.dy,w,h:cutoff});
    if (prev && !reducedMotion.matches && (prev.dx!==best.dx || prev.dy!==best.dy)) {
      best.from=[prev.dx,prev.dy];
      layout.animating=true;
    }
    layout.offsets.set(i,best);
  }
  parkingLayout=layout;
  return layout;
}
function drawMarkers(small,font) {
  const rows=options();
  if (!rows.length) {parkingLayout=null;return null;}
  const layout=parkLabels(small,font);
  const t=layout.animating ? Math.min(1,(performance.now()-layout.start)/155) : 1;
  const ease=1-(1-t)**3;
  if (t<1) redraw();
  for (let i=0;i<rows.length;i++) {
    if (heatMode && i!==active) continue;
    const item=rows[i],pt=screen(xy(item.latitude,item.longitude));
    const o=layout.offsets.get(i);
    if (!o) {
      if (pt[0]>=-4 && pt[0]<=W+4 && pt[1]>=-4 && pt[1]<=H+4) {
        markers.push({pt,label:pt,i,w:14,dot:true});
      }
      continue;
    }
    const {dx,dy,w,text,from}=o;
    const label=[pt[0]+dx,pt[1]+dy];
    if (from && t<1) {
      label[0]+=(from[0]-dx)*(1-ease);
      label[1]+=(from[1]-dy)*(1-ease);
    }
    // A clipped label keeps moving with its anchor across the edge. Never
    // clamp it to the frame or reassign a visible neighbour to its slot.
    const marker={pt,label,i,w,text};
    if (i===active) markers.unshift(marker); else markers.push(marker);
  }
  return layout;
}
let pulse=null;
function highlightPoint(worldPoint,colour) {
  pulse=reducedMotion.matches?null:{worldPoint,colour,start:performance.now()};
  redraw();
}
function paintPulse() {
  if (!pulse) return;
  const t=(performance.now()-pulse.start)/350;
  if (t>=1 || reducedMotion.matches) {pulse=null;return;}
  ctx.save();
  ctx.globalAlpha=.85*(1-t);
  circle(...screen(pulse.worldPoint),7+16*t,"transparent",pulse.colour,2.5);
  ctx.restore();
  redraw();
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
  const origin = screen(pinPreview || pin), [ox, oy] = origin;
  const r = selected();
  const dark=document.documentElement.dataset.theme==="dark";
  const edge=dark?"#101b24":"#ffffff", walk=dark?"#4de6b3":"#006b54";
  if (heatMode) drawHeat();
  if (!pinPreview && r && showDrive && routePath(r)?.length) {
    const end = screen(xy(r.latitude, r.longitude));
    const track = routePath(r).map(p => screen(xy(...p)));
    const start = r.driver_path && driver ? screen(xy(driver.latitude,driver.longitude)) : origin;
    if (start!==origin) circle(...start,7,"#226bc4","white");
    linePath([start, track[0]], dark?"#d2dfed":"#465e74", 2.5, [1,5]);
    linePath([track[track.length - 1], end], dark?"#d2dfed":"#465e74", 2.5, [1,5]);
    linePath(track, edge, 8);
    linePath(track, dark?"#75b7ff":"#2465c8", 5);
  }
  if (!pinPreview && r && !showDrive && r.walk?.path) {
    const parking = screen(xy(r.latitude, r.longitude));
    const route = r.walk.path.map(p => screen(xy(...p)));
    for (const gap of [[parking, route[0]], [route[route.length-1], origin]]) {
      linePath(gap, edge, 5);
      linePath(gap, dark?"#ccd9e1":"#506e7e", 2.8, [1, 5]);
    }
    linePath(route, edge, 8);
    linePath(route, walk, 4.8, [6, 8]);
  }
  const small = H < 420 || W < 495;
  const font = "bold "+(small?13:14)+"px -apple-system, BlinkMacSystemFont, Arial, 'Liberation Sans', sans-serif";
  const layout=drawMarkers(small,font);
  for (const {pt,label,dot,i} of [...markers].reverse()) {
    if (dot) continue;
    linePath([pt,label],"#ffffff",i===active?5:3.5);
    linePath([pt,label],i===active?"#1b2a36":markerColour(options()[i]),i===active?2.75:1.8);
  }
  for (const {label:[x,y], i, w, text,dot} of [...markers].reverse()) {
    if (dot) continue;
    const fill = i===active ? "#1b2a36" : markerColour(options()[i]);
    const boost=i===active?4:0;
    roundedBox(x,y,w+boost,small?31+boost:36+boost,18+boost/2,fill,i===active?"#fff":dark?"#9cabb4":"#fff");
    if (!small) {
      circle(x-w/2+18, y, 12, "#ffffff");
      textAt(String(data.offset+i+1), x-w/2+18,y,"bold 11px Arial",fill);
    }
    textAt(text, x+(small?0:12), y, font, "#fff");
  }
  if (!small && (pinPreview || layout?.dy!=null)) {
    const title=pinPreview?(overLand(pinPreview)?"New destination":"Outside map"):layout.title;
    ctx.font=font;
    const tw=pinPreview?Math.ceil(ctx.measureText(title).width+24):layout.width;
    const ty=oy+(pinPreview?-62:layout.dy);
    roundedBox(ox,ty,tw,30,9,dark?"#202b32":"#fff");
    textAt(title,ox,ty,font,dark?"#f8fafc":"#263e3b");
  }
  // Draw true location dots last, including while the labels ease into
  // place after a zoom. The point itself is never interpolated or clamped.
  for (const {pt,i,dot} of [...markers].reverse()) {
    const fill=i===active?"#1b2a36":markerColour(options()[i]);
    if (i===active) circle(...pt,11,"#1b2a362e");
    circle(...pt,i===active?6.5:dot?3.5:4.7,fill,"white",dot?1.3:2);
    if (i===active) circle(...pt,2.1,"white");
  }
  paintPulse();
  ctx.save();
  ctx.translate(ox, oy);
  ctx.beginPath();
  ctx.moveTo(0, 0);
  ctx.bezierCurveTo(-3, -7, -16, -16, -16, -26);
  ctx.arc(0, -26, 16, Math.PI, 2 * Math.PI);
  ctx.bezierCurveTo(16, -16, 3, -7, 0, 0);
  ctx.shadowBlur=9;ctx.shadowColor="#18293f55";ctx.shadowOffsetY=3;
  ctx.fillStyle = pinPreview && !overLand(pinPreview) ? "#657571" : "#ff5a45";
  ctx.fill();
  ctx.shadowColor="transparent";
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
// Pan and zoom use the last committed view. A press becomes either a tap, a
// drag, or a pinch. Returning to one finger never drops a destination pin.
const pointers = new Map();
let gesture=null, safariPinch=null;
function zoomBy(factor,p=[W/2,H/2],duration=120) {
  if (!Number.isFinite(factor) || factor<=0 || factor===1) return;
  const previous = motion?.wheel && (motion.to.z-scale)*(factor-1)>0 ?
    motion.to : {c:center,z:scale};
  takeControl();
  const z = zoomLimit(previous.z*factor);
  const c = previous.c.map((v,i)=>v+(p[i]-(i?H:W)/2)*(1/previous.z-1/z));
  camera(c,z,duration);
  if (motion) motion.wheel=true;
}
$("plus").onclick = () => zoomBy(1.5);
$("minus").onclick = () => zoomBy(1/1.5);
$("focus").onclick = () => { viewRevision++; fit(); };
$("recenter").onclick = centerPin;
canvas.addEventListener("wheel", e => {
  e.preventDefault();
  if (!paths || pointers.size || safariPinch || !e.deltaY) return;
  const pixels=e.deltaY*(e.deltaMode===1 ? 16 : e.deltaMode===2 ? H : 1);
  const change=Math.max(-.38,Math.min(.38,-pixels*(e.ctrlKey ? .009 : .0026)));
  // Precision trackpads already deliver smooth deltas. Apply them before
  // the next frame rather than restarting a new animation on every event.
  zoomBy(Math.exp(change),point(e),e.ctrlKey || Math.abs(pixels)<48 ? 0 : 95);
}, {passive:false});
// Safari on macOS sends trackpad pinch events through GestureEvent.
canvas.addEventListener("gesturestart", e=>{
  e.preventDefault();
  if (pointers.size<2) {takeControl(); safariPinch=1;}
}, {passive:false});
canvas.addEventListener("gesturechange", e=>{
  e.preventDefault();
  if (safariPinch && pointers.size<2 && e.scale>0) {
    zoomBy(e.scale/safariPinch, Number.isFinite(e.clientX)?point(e):[W/2,H/2], 0);
    safariPinch=e.scale;
  }
}, {passive:false});
canvas.addEventListener("gestureend", e=>{e.preventDefault();safariPinch=null;redraw();},{passive:false});
function pinchGeometry() {
  const [a,b]=pointers.values();
  return {mid:[(a[0]+b[0])/2,(a[1]+b[1])/2],dist:Math.max(8,gap(a,b))};
}
function beginPan(p,noTap=false) {
  const base=pin && screen(pin);
  const drag=!noTap && base && gap([base[0],base[1]-21],p)<25 &&
    !markers.some(m=>!m.dot && Math.abs(p[0]-m.label[0])<m.w/2 && Math.abs(p[1]-m.label[1])<16);
  gesture={start:p, last:p, base, drag, moved:noTap};
}
function movePointer(e) {
  const g=gesture;
  if (!g || !pointers.has(e.pointerId)) return;
  const p=point(e);
  pointers.set(e.pointerId,p);
  if (pointers.size>=2) {
    const {mid,dist}=pinchGeometry(), anchor=world(g.mid);
    scale=zoomLimit(scale*dist/g.dist);
    center=onLand([anchor[0]-(mid[0]-W/2)/scale,anchor[1]-(mid[1]-H/2)/scale]);
    gesture={mid,dist}; redraw(); return;
  }
  if (!g.moved && gap(g.start,p)<(e.pointerType==="touch"?8:5)) return;
  if (!g.moved) {takeControl(); canvas.classList.add("moving");}
  g.moved=true;
  if (g.drag) {
    // The tip follows the actual pointer. Releasing the pin commits this
    // same coordinate regardless of where its head was grabbed.
    pinPreview=world(p);
  } else {
    // Incremental deltas allow immediate reversal even at the coastline.
    center=onLand(center.map((c,i)=>c-(p[i]-g.last[i])/scale));
  }
  g.last=p; redraw();
}
canvas.onpointerdown=e=>{
  if (!paths || e.button!==0 || pointers.size>=2) return;
  motion=null;
  canvas.setPointerCapture(e.pointerId);
  const p=point(e);
  pointers.set(e.pointerId,p);
  if (pointers.size===1) beginPan(p);
  else {
    takeControl(); safariPinch=null;
    if (gesture?.drag) pinPreview=null;
    gesture=pinchGeometry(); redraw();
  }
};
canvas.onpointermove=movePointer;
function dropPin(candidate) {
  pinPreview=null;
  if (!candidate || !overLand(candidate)) {
    mapHint("Choose a spot inside the downtown map. Your destination hasn’t changed.");
    redraw();
    return;
  }
  mapHint("");
  takeControl();
  highlightPoint(candidate,"#ff5a45");
  search(0,"",candidate);
}
function finishPointer(e,cancelled=false) {
  if (!pointers.has(e.pointerId)) return;
  if (!cancelled) movePointer(e);
  const g=gesture;
  pointers.delete(e.pointerId);
  if (pointers.size) {
    beginPan(pointers.values().next().value,true);
    return;
  }
  canvas.classList.remove("moving");
  gesture=null;
  redraw();
  if (cancelled) {
    if (g.drag) pinPreview=null;
    redraw(); return;
  }
  if (g.moved) {
    if (g.drag) dropPin(pinPreview);
    return;
  }
  // Tap the exact dot or its price bubble. At very close coordinates
  // choose the nearest dot instead of the first rectangle in draw order.
  const nearest=markers.reduce((best,m)=>{
    const distance=gap(m.pt,g.start);
    return distance<best.distance?{distance,m}:best;
  },{distance:e.pointerType==="touch"?12:8});
  if (nearest.m) {selectRow(nearest.m.i,false,true);return;}
  if (g.drag) return;
  const hit=m=>Math.abs(m.label[0]-g.start[0])<=Math.max(m.w/2+2,e.pointerType==="touch"?22:0) &&
    Math.abs(m.label[1]-g.start[1])<=(m.dot?10:e.pointerType==="touch"?22:19);
  const marker=markers.find(m=>!m.dot && hit(m)) || markers.find(hit);
  if (marker) {selectRow(marker.i,false,true);return;}
  const heatHit=heatHits.find(h=>gap([h.x,h.y],g.start)<=h.r);
  if (heatMode && heatHit) {
    takeControl(); toggleHeat(); search(0,heatHit.id);
    return;
  }
  dropPin(world(g.start));
}
canvas.onpointerup=e=>finishPointer(e);
canvas.onpointercancel=canvas.onlostpointercapture=e=>finishPointer(e,true);
new ResizeObserver(() => {
  const w=canvas.clientWidth, h=canvas.clientHeight, dpr=window.devicePixelRatio||1;
  if (!w || !h || (W===w && H===h && canvas.width===Math.round(w*dpr))) return;
  W=w; H=h;
  canvas.width=Math.round(W*dpr); canvas.height=Math.round(H*dpr);
  ctx.setTransform(dpr,0,0,dpr,0,0);
  motion=null;
  if (manualView) scale=zoomLimit(scale);
  refreshView();
}).observe(canvas);
canvas.tabIndex=0;
canvas.onkeydown=e=>{
  const steps={ArrowLeft:[-1,0],ArrowRight:[1,0],ArrowDown:[0,1],ArrowUp:[0,-1]};
  if (Object.hasOwn(steps,e.key)) {
    e.preventDefault(); takeControl();
    center=onLand(center.map((n,i)=>n+steps[e.key][i]*60/scale));
    redraw();
  } else if (["+","=","-"].includes(e.key)) {
    e.preventDefault(); zoomBy(e.key==="-"?1/1.5:1.5);
  } else if (e.key==="Home") {
    e.preventDefault(); $("focus").click();
  } else if (e.key.toLowerCase()==="c" && !e.metaKey && !e.ctrlKey) {
    e.preventDefault(); centerPin();
  }
};
