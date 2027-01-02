import { request } from "./api.js";
import {
  addWallMinutes, canCompare, clock, shortAddress, shortMoney, timeRange, tripDay,
  vancouverNow,
} from "./format.js";
import { selected, trip } from "./state.js";
import { $, action, list, make } from "./ui.js";

let search;

function syncTrip() {
  const value=$("arrival").value;
  if (!value) return;
  const day=tripDay(value), time=clock(value);
  const btn=$("open-time");
  btn.querySelector("span").textContent=day+" · "+time;
  btn.setAttribute("aria-label","Change Vancouver arrival, "+day+" at "+time);
}
const timeDay=$("time-date"), timeHour=$("time-hour"), timeMinute=$("time-minute");
function setPeriod(pm) {
  $("time-am").setAttribute("aria-pressed",String(!pm));
  $("time-pm").setAttribute("aria-pressed",String(pm));
}
function timeDraft() {
  if (!timeDay.value || !timeDay.validity.valid) return "";
  const h=Number(timeHour.value)%12+($("time-pm").getAttribute("aria-pressed")==="true"?12:0);
  return timeDay.value+"T"+String(h).padStart(2,"0")+":"+timeMinute.selectedOptions[0].textContent;
}
// The week follows the selected Vancouver calendar date, even on devices
// in other time zones. The date field remains available for any other week.
let weekStart="", compareContext=null, quoteTimer, quoteController, quoteVersion=0;
function dayText(day,options) {
  return new Date(day+"T12:00Z").toLocaleDateString("en-CA",{...options,timeZone:"UTC"});
}
function updateWeek(now,day) {
  const today=now.slice(0,10);
  const span=$("date-week");
  if (!weekStart || day<weekStart || day>addWallMinutes(weekStart+"T12:00",6*1440).slice(0,10)) {
    weekStart=day>=today && day<=addWallMinutes(now,6*1440).slice(0,10)?today:day;
    const lastStart=addWallMinutes(timeDay.max+"T12:00",-6*1440).slice(0,10);
    if (weekStart>lastStart) weekStart=lastStart;
    span.replaceChildren();
    for (let i=0;i<7;i++) {
      const iso=addWallMinutes(weekStart+"T12:00",i*1440).slice(0,10);
      const b=action("",()=>{timeDay.value=iso;previewTime();},"date-pick");
      b.dataset.day=iso;
      b.setAttribute("aria-label",dayText(iso,{weekday:"long",month:"long",day:"numeric",year:"numeric"}));
      b.append(make("span",dayText(iso,{weekday:"short"})),make("b",String(+iso.slice(-2))));
      span.append(b);
    }
  }
  for (const button of span.children) button.setAttribute("aria-pressed",String(button.dataset.day===day));
}
function stopQuote() {
  ++quoteVersion;
  clearTimeout(quoteTimer);
  quoteController?.abort();
  quoteController=null;
}
function compareDraft(draft,duration) {
  stopQuote();
  const entry=compareContext, output=$("time-quote");
  output.hidden=!entry || !draft;
  output.replaceChildren();
  if (!entry || !draft) return;
  const {row,base,input}=entry;
  entry.match=false;
  const apply=$("time-apply");
  apply.textContent="Update prices";
  function quote(item) {
    const comparable=canCompare(item), same=item?.id===row?.id && !!row;
    entry.match=same;
    apply.disabled=false;
    apply.textContent="Update prices";
    const info=make("span",same?shortAddress(row):"Other parking");
    const total=make("strong");
    if (same && comparable) {
      total.textContent=shortMoney(item.estimated_total_cad)+" total";
      if (duration===base.duration_minutes && canCompare(row)) {
        const difference=(Math.round(row.estimated_total_cad*100)-Math.round(item.estimated_total_cad*100))/100;
        if (difference>0) total.textContent+=" · Save "+shortMoney(difference);
        else if (difference<0) total.textContent+=" · "+shortMoney(-difference)+" more";
        else total.textContent+=" · Same price";
      }
      if (item.estimated_total_cad===0) info.textContent+=" · Check signs";
      if (item.event_sensitive) info.textContent+=" · Check event rates";
      apply.textContent="Try "+clock(draft);
    } else if (same) {
      total.textContent="Confirm the price or access here.";
    } else {
      info.textContent=row?"No matching price at this spot.":"Choose a time to search.";
      total.textContent=comparable?"Nearby from "+shortMoney(item.estimated_total_cad):"Check other parking";
      apply.textContent="See parking";
    }
    output.replaceChildren(info,total);
  }
  if (row && duration===base.duration_minutes) {
    if (draft===base.arrival) {quote(row);return;}
    const known=row.alternatives?.find(s=>s.arrival===draft);
    if (known && Number.isFinite(known.total)) {quote({...row,estimated_total_cad:known.total});return;}
  }
  // Use the same filters and search engine for any custom minute or date.
  // An obsolete reply cannot replace the most recent edit.
  apply.disabled=true;
  apply.textContent="Checking…";
  output.textContent="Checking this stay…";
  const version=quoteVersion;
  quoteTimer=setTimeout(async()=>{
    const controller=new AbortController();
    quoteController=controller;
    try {
      const response=await request("/api/search",{...input,offset:0,limit:1,focus:row?.id || "",
        arrival:draft,duration_minutes:duration},controller.signal);
      if (version!==quoteVersion) return;
      if (trip.data!==base) {
        output.textContent="Your trip changed. Reopen the comparison.";
        return;
      }
      const found=response.options.find(o=>o.id===row?.id);
      const nearby=response.recommendations?.Cheapest;
      quote(found || (nearby?{id:nearby.id,estimated_total_cad:nearby.total}:null));
    } catch (err) {
      if (version!==quoteVersion || err.name==="AbortError") return;
      apply.disabled=false;
      apply.textContent="Check parking";
      output.textContent=err.name==="TypeError"?"Couldn’t check the price. Try again.":err.message;
    }
  },220);
}
function previewTime() {
  const draft=timeDraft(), now=vancouverNow();
  const tomorrow=addWallMinutes(now,1440).slice(0,10);
  $("time-today").setAttribute("aria-pressed",String(timeDay.value===now.slice(0,10)));
  $("time-tomorrow").setAttribute("aria-pressed",String(timeDay.value===tomorrow));
  $("time-tomorrow").disabled=tomorrow>timeDay.max;
  $("time-minus").disabled=!draft || addWallMinutes(draft,-15)<$("arrival").min;
  $("time-plus").disabled=!draft || addWallMinutes(draft,15)>$("arrival").max;
  const duration=+$("time-duration").value;
  if (draft) updateWeek(now,draft.slice(0,10));
  const inRange=draft && addWallMinutes(draft,duration-1)<=$("arrival").max;
  $("time-apply").disabled=!inRange;
  $("time-preview").textContent=inRange ?
    dayText(draft.slice(0,10),{weekday:"short",month:"short",day:"numeric"})+" · "+
    timeRange(draft,addWallMinutes(draft,duration)) : "Choose a stay within 2026 or 2027.";
  compareDraft(inRange?draft:"",duration);
}
function setDraft(value) {
  const h=Number(value.slice(11,13));
  timeDay.value=value.slice(0,10);
  timeHour.value=String(h%12 || 12);
  timeMinute.value=String(Number(value.slice(14,16)));
  setPeriod(h>=12);
  previewTime();
}
function editTime(compare=false) {
  weekStart="";
  compareContext=compare && trip.data && trip.lastInput ? {row:selected(),base:trip.data,input:trip.lastInput,match:false} : null;
  $("time-title").textContent=compareContext?"Compare arrival times":"Arrival in Vancouver";
  $("time-apply").textContent="Update prices";
  $("time-duration").value=$("duration").value;
  setDraft($("arrival").value || vancouverNow());
  $("time-dialog").showModal();
  $("time-dialog").scrollTop=0;
}
function tryArrival(arrival,focus="",duration=trip.data?.duration_minutes) {
  if (!trip.data || list.hasAttribute("aria-busy")) return;
  const undo={arrival:trip.data.arrival,id:selected()?.id || "",duration:trip.data.duration_minutes};
  $("arrival").value=arrival;
  $("duration").value=String(duration);
  search(0,focus,null,undo);
}
function undoArrival() {
  if (!trip.previousTime) return;
  const prev=trip.previousTime;
  $("arrival").value=prev.arrival;
  $("duration").value=String(prev.duration);
  search(0,prev.id);
}

function initTime(onSearch) {
  search = onSearch;
  timeDay.min=$("arrival").min.slice(0,10);
  timeDay.max=$("arrival").max.slice(0,10);
  for (let h=1;h<=12;h++) timeHour.add(new Option(h,h));
  for (let m=0;m<60;m++) timeMinute.add(new Option(String(m).padStart(2,"0"),m));
  for (const o of $("duration").options) $("time-duration").add(o.cloneNode(true));
  $("open-time").onclick=()=>editTime();
  $("time-dialog").addEventListener("close",()=>{
    if (!$("time-dialog").open) {stopQuote();compareContext=null;}
  });
  $("time-now").onclick=()=>setDraft(vancouverNow());
  $("time-ten").onclick=()=>setDraft((timeDay.value || vancouverNow().slice(0,10))+"T22:00");
  $("time-today").onclick=()=>{timeDay.value=vancouverNow().slice(0,10);previewTime();};
  $("time-tomorrow").onclick=()=>{timeDay.value=addWallMinutes(vancouverNow(),1440).slice(0,10);previewTime();};
  $("time-plus").onclick=()=>setDraft(addWallMinutes(timeDraft(),15));
  $("time-minus").onclick=()=>setDraft(addWallMinutes(timeDraft(),-15));
  $("time-am").onclick=()=>{setPeriod(false);previewTime();};
  $("time-pm").onclick=()=>{setPeriod(true);previewTime();};
  $("time-form").oninput=$("time-form").onchange=previewTime;
  $("time-cancel").onclick=()=>$("time-dialog").close();
  $("time-form").onsubmit=e=>{
    e.preventDefault();
    const value=timeDraft(), duration=$("time-duration").value;
    if (!value || $("time-apply").disabled) return;
    const comparison=compareContext;
    stopQuote();
    $("time-dialog").close();
    if ($("arrival").value===value && $("duration").value===duration && trip.data) return;
    if (comparison && comparison.base===trip.data) {
      tryArrival(value,comparison.match?comparison.row.id:"",Number(duration));
      return;
    }
    $("arrival").value=value;
    $("duration").value=duration;
    search();
  };
}

export { editTime, initTime, syncTrip, tryArrival, undoArrival };
