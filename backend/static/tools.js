import { fetchJSON } from "./api.js";
import { setPanel } from "./community.js";
import { money, timeRange } from "./format.js";
import { heatMode, invalidateBase, toggleHeat } from "./map.js";
import { shareSearch } from "./personal.js";
import { reviewReports } from "./reports.js";
import { compareArrivals, showSavings } from "./savings.js";
import { selected, trip } from "./state.js";
import { store } from "./storage.js";
import { $, action, field, glyph, line, make, panel, tips, withIcon } from "./ui.js";

let ocrAvailable=false, calendarLoaded=false;
function analyseSign(text,arrival,duration){
  const message=["Read every sign at the exact stall. This check cannot establish permission."];
  const value=text.toUpperCase().replace(/[–—]/g,"-").trim();
  const parts=value.split(/\n/).filter(Boolean);
  if(!value)return ["Enter the sign text first."];
  const cautions=value.match(/RESIDENT\w*|PERMIT\w*|EXCEPT\w*|LOADING|COMMERCIAL|PASSENGER|TEMPORARY|CONSTRUCTION|HOLIDAY\w*|[←→↔<>]/g);
  if(cautions)message.push("Check conditions and direction on site · "+[...new Set(cautions)].join(", ")+".");
  if(parts.length>1)message.push("Multiple lines. Check which times, arrows and exceptions belong together.");
  const from=new Date(arrival+"Z");
  const minute=from.getUTCHours()*60+from.getUTCMinutes();
  const days=["SUN","MON","TUE","WED","THU","FRI","SAT"];
  for(const p of parts){
    const restriction=p.match(/NO (?:STOPPING|PARKING)|PERMIT ONLY|LOADING ZONE|STREET CLEANING/);
    if (restriction)message.push("Posted restriction detected · "+restriction[0]+".");
    const limit=p.match(/\b(\d{1,3})\s*(HOURS?|HRS?|H|MINS?|MINUTES?)\b/);
    if(limit){
      const n=+limit[1]*(limit[2][0]==="H"?60:1);
      message.push("Possible "+n+" min limit. "+(n<duration?"Requested duration exceeds it if applicable.":"Check whether it applies for the full stay."));
    }
    const run=p.match(/\b(SUN|MON|TUE|WED|THU|FRI|SAT)[A-Z]*\s*(?:-|TO)\s*(SUN|MON|TUE|WED|THU|FRI|SAT)[A-Z]*\b/);
    const window=p.match(/\b(\d{1,2})(?::([0-5]\d))?\s*(AM|PM)?\s*(?:-|TO)\s*(\d{1,2})(?::([0-5]\d))?\s*(AM|PM)?\b/);
    if(run)message.push("Day range · "+run[1]+" to "+run[2]+".");
    if(!window || (!run && !/DAILY|EVERY DAY/.test(p)))continue;
    function clockMinute(h,m,ampm){
      if(ampm && (+h>12||+h<1) || !ampm && (+h>23||!m))return NaN;
      return (ampm?(+h%12)+(ampm==="PM"?12:0):+h)*60+Number(m||0);
    }
    const a=clockMinute(...window.slice(1,4)),b=clockMinute(...window.slice(4,7));
    if (!(Number.isFinite(a)&&Number.isFinite(b)) || a===b || !!window[3]!==!!window[6])continue;
    for(let d=-1;d<2;d++){
      const weekday=(from.getUTCDay()+7+d)%7;
      if(run && (weekday-days.indexOf(run[1])+7)%7>(days.indexOf(run[2])-days.indexOf(run[1])+7)%7)continue;
      if (minute+duration>a+1440*d && minute<b+1440*(d+(b<a?1:0))){
        message.push("Your stay overlaps "+window[0]+". Confirm restrictions before parking.");break;
      }
    }
  }
  if(message.length===1)message.push("No reliable rule extracted. Check the full text and arrows.");
  return message;
}
async function signPhoto(file,box,result){
  if(!file || file.size>8000000 || !/^image\/(jpeg|png|webp)$/.test(file.type)){
    result.textContent="Choose a JPEG, PNG or WebP image under 8 MB.";return;
  }
  if (!ocrAvailable || !["localhost","127.0.0.1"].includes(location.hostname))return;
  result.textContent="Reading locally…";
  try{
    const image=await createImageBitmap(file);
    const scale=Math.min(1,1280/Math.max(image.width,image.height));
    const c=make("canvas"), w=c.width=Math.round(image.width*scale),h=c.height=Math.round(image.height*scale);
    const ctx=c.getContext("2d");ctx.drawImage(image,0,0,w,h);image.close();
    const rgb=ctx.getImageData(0,0,w,h).data, body=new Uint8Array(w*h);
    let total=0,sum=0;
    for(let i=0;i<body.length;i++){
      const n=body[i]=(rgb[i*4]*.299+rgb[i*4+1]*.587+rgb[i*4+2]*.114);
      total+=n;sum+=n*n;
    }
    if(Math.min(w,h)<100||Math.max(w,h)<320||sum/body.length-(total/body.length)**2<300){
      result.textContent="Photo too small or low contrast. Fill the frame and try better light.";return;
    }
    const response=await fetchJSON("/api/sign",{
      method:"POST",headers:{"Content-Type":"application/octet-stream","X-Width":w,"X-Height":h},body,
    });
    box.value=response.text;result.textContent="Check every line, digit and arrow before continuing.";
  }catch(err){
    result.textContent=err.name==="Error" ? err.message : "Unable to read this image. Try a clearer photo or enter the text.";
  }
}
function signPanel(){
  const c=panel("Check a parking sign");
  if(!trip.data) {line(c,"","Set your trip first.");return;}
  line(c,"Your stay",trip.data.arrival.slice(0,10)+" · "+timeRange(trip.data.arrival,trip.data.departure));
  const label=make("label","Enter or correct the sign text");
  const box=make("textarea");box.rows=5;box.maxLength=2000;box.id="sign-text";
  const result=make("div");result.setAttribute("role","status");
  if(ocrAvailable&&["localhost","127.0.0.1"].includes(location.hostname)){
    line(c,"","Selected photos are reduced to grayscale in this browser and processed on this computer. No photo is saved.");
    const file=field(c,"Photo of one sign","photo","","file");
    file.accept="image/png,image/jpeg,image/webp";
    file.onchange=()=>{box.value="";signPhoto(file.files[0],box,result);file.value="";};
  }else line(c,"","Photo reading is off. Enter the text below. Include times, days, exceptions and arrows.");
  label.append(box);c.append(label,action("Check this stay",()=>{
    result.replaceChildren(...analyseSign(box.value,trip.data.arrival,trip.data.duration_minutes).map(t=>make("p",t)));
  },"primary"),result);
}
function areaPrices(){
    const body=panel("Prices by area");
    line(body,"","Median comparable estimate per area for the current stay and filters. Counts refer to stops, not vacancies.");
    const areas=new Map();
    for(const [,,price,,area] of trip.data?.heat||[]){
      if(!areas.has(area))areas.set(area,[]);
      areas.get(area).push(price);
    }
    if(!areas.size)line(body,"","No supported prices.");
    for(const [area,values] of areas) {
      values.sort((a,b)=>a-b);
      const mid=(values[Math.floor((values.length-1)/2)]+values[Math.floor(values.length/2)])/2;
      line(body,area,money(mid)+" · "+values.length+" stops");
    }
}
function clearLocalData(){
    const body=panel("Clear local data?");
    line(body,"","This ends your timer and removes local history, favourites, preferences and reports.");
    body.append(action("Delete from this browser",()=>{
      const ok=["session","reports","recent","favourites","history","preferences","theme"].map(k=>store.set(k,null)).every(Boolean);
      if(ok) location.reload();
    },"link danger"));
}
function settingsPanel(){
  $("panel").close();
  $("price-layer").checked=heatMode;
  $("preferences").showModal();
}
function morePanel(){
  const c=panel("More");
  const tool=(name,icon,fn,enabled=true)=>{
    const b=withIcon(action(name,fn,"tool"),icon);
    b.disabled=!enabled;
    b.append(glyph("right"));
    c.append(b);
  };
  tool("Settings","settings",settingsPanel);
  c.append(make("h3","Plan your visit"));
  tool("Ways to save","ticket",showSavings,!!trip.data);
  tool("Compare arrival times","clock",compareArrivals,!!selected());
  tool("Price map by area","layers",areaPrices,!!trip.data);
  tool("Share current search","share",shareSearch,!!trip.data);
  c.append(make("h3","Local information"));
  tool("Community tips","chat",()=>{
    $("panel").close();
    if (document.body.classList.contains("collapsed")) $("collapse").click();
    setPanel(true);
  },!!trip.data && !tips.hidden);
  tool("Check a parking sign","sign",signPanel,!!trip.data);
  tool("Review local reports","flag",reviewReports);
  tool("About rates and distances","info",()=>{$("panel").close();$("info").click();});
  line(c,"",calendarLoaded?"Local calendar loaded. Confirm event prices on site.":
    "Downtown Vancouver · No live event feed. Select Event parking in Filters to check affected rates.");
}

function initTools() {
  $("tools").onclick=morePanel;
  $("settings").onclick=settingsPanel;
  $("clear-storage").onclick=()=>{$("preferences").close();clearLocalData();};
  $("about-rates").onclick=()=>{$("preferences").close();$("info").click();};
  $("price-layer").onchange=toggleHeat;
  $("street-labels").onchange = invalidateBase;
}

function setCapabilities(meta) {
  ocrAvailable = meta.sign_ocr;
  calendarLoaded = meta.calendar_loaded;
}

export { initTools, setCapabilities };
