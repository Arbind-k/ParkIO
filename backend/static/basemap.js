// The static street layer owns its label layout, bridge context and bitmap caches.
// A draw receives a camera snapshot and cannot change the interactive map.
import { $ } from "./ui.js";

let paths, labels;

function loadLayers(mapPaths, mapLabels, lines) {
  paths = mapPaths;
  labels = mapLabels;
  baseCache = null;
  neighbourhood = null;
  surroundings = lines && Object.fromEntries(
    Object.entries(lines).map(([key, path]) => [key, new Path2D(path)])
  );
}

function clearBaseCache() {
  baseCache = null;
}

// Resolve collisions in map space, independent of the visible rectangle.
// The same street labels now slide in and out at both edges of a pan.
let streetPlan;
function streetLabels(scale) {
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
function outsideGrid(ctx, dark, {center, H, scale}) {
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
function bridges(ctx, dark, size, scale) {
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
function mapBase(ctx, view) {
  const { W, H, scale, center, moving } = view;
  const dark=document.documentElement.dataset.theme==="dark", dpr=window.devicePixelRatio||1;
  const pad=Math.round(Math.min(180,Math.max(72,W*.18)));
  const width=Math.ceil((W+pad*2)*dpr),height=Math.ceil((H+pad*2)*dpr);
  if (!paths || moving || width * height > 9000000) {
    paintMap(ctx, dark, 0, view);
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
  paintMap(paint, dark, pad, view);
  baseCache={key,tile,center:[...center]};
  ctx.drawImage(tile,-pad,-pad,width/dpr,height/dpr);
}
function paintMap(ctx, dark, pad, view) {
  const { W, H, scale, center, screen } = view;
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
  outsideGrid(ctx, dark, view);
  stroke("coast",dark?"#28434b":"#d9e9e6",Math.max(2,scale*9));
  fill("coast", dark ? "#242f38" : "#f5f4ef");
  fill("blocks", dark ? "#1d272f" : "#e6eae9");
  fill("parks", dark ? "#1c453b" : "#badebf");
  const size = Math.min(1.7, Math.max(0.38, scale));
  stroke("streets", dark ? "#435360" : "#ffffff", 7 * size);
  stroke("paths", dark ? "#35434d" : "#fcfcf7", 4 * size);
  stroke("major", dark ? "#46545b" : "#dad4c4", 12 * size);
  stroke("major", dark ? "#596471" : "#fff9e7", 10 * size);
  bridges(ctx, dark, size, scale);
  ctx.restore();
  ctx.textAlign = "center";
  ctx.textBaseline = "middle";
  ctx.lineJoin = "round";
  if (!$("street-labels").checked) return;
  for (const [a,b,angle,label,main] of streetLabels(scale)) {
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

export { clearBaseCache, loadLayers, mapBase };
