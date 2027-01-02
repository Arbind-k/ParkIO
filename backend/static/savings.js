import { canCompare, clock, money, short, shortAddress, shortMoney, tripDay, vancouverNow } from "./format.js";
import { selected, trip } from "./state.js";
import { editTime, tryArrival, undoArrival } from "./time.js";
import { $, action, line, list, make, notes, panel, timing } from "./ui.js";

function rateButton(label, arrival, focus="") {
  const btn = make("button", label, "try");
  btn.type = "button";
  btn.onclick = () => tryArrival(arrival,focus);
  return btn;
}
const atTime=value=>clock(value)+(value.slice(0,10)!==trip.data.arrival.slice(0,10)?" next day":"");
function howLong(minutes) {
  const h=Math.floor(minutes/60), m=minutes%60;
  return [h?h+"h":"",m?m+" min":""].filter(Boolean).join(" ");
}
const waitLabel=minutes=>trip.data.arrival<vancouverNow() ? howLong(minutes)+" later" : "Wait "+howLong(minutes);
function elsewhere(r) {
  const next=trip.data.free_later;
  if (!next || r?.status==="waived" || r?.later?.estimated_total_cad===0) return null;
  return {...next, same:!!r && next.id===r.id, savings_cad:canCompare(r)?r.estimated_total_cad:null};
}
function usefulWaits(r) {
  const steps=r?.time_savings || [];
  // Avoid crowding the card with penny differences near a rate boundary.
  return steps.filter((s,i)=>s.savings_cad>=.25 || i===steps.length-1);
}
function quickWait(r) {
  // A short alternative is useful when the cheapest start is hours away.
  const steps=usefulWaits(r).slice(0,-1);
  if (!steps.length) return null;
  const target=Math.min(60,r.later.wait_minutes/2);
  return steps.reduce((best,s)=>Math.abs(s.wait_minutes-target)<Math.abs(best.wait_minutes-target)?s:best);
}
function walkChange(r,spot) {
  const a=r?.walk?.minutes, b=spot.walk_minutes;
  if (b==null) return "Walk unavailable";
  if (a==null) return b+" min walk";
  if (a===b) return b+" min walk · same time";
  return b+" min walk · "+Math.abs(b-a)+" min "+(b>a?"longer":"shorter");
}
function showSavings() {
  if (!trip.data || list.hasAttribute("aria-busy")) return;
  const r=selected(), earliest=trip.data.arrival, base=trip.data, steps=usefulWaits(r), nearby=elsewhere(r);
  const content=panel("Ways to save");
  const deck=make("div",undefined,"save-deck");
  const lead=make("div",undefined,"save-current");
  lead.append(make("strong",r?shortAddress(r):short(trip.data.destination.label)),
    make("span",tripDay(earliest)+" · "+clock(earliest)+" · "+howLong(trip.data.duration_minutes)+
      (r?" · "+shortMoney(r.estimated_total_cad)+(r.tax_extra?" + tax":""):"")));
  const change=action("Compare another date or time",()=>{
    $("panel").close();
    if (trip.data===base) editTime(true);
  },"save-date");
  lead.append(change);
  deck.append(lead);
  function deal(title,info,amount,value,apply,tag) {
    const b=action("",()=>{
      $("panel").close();
      if (trip.data===base) apply();
    },"save-choice");
    b.dataset.kind=tag;
    const left=make("span"),right=make("span");
    left.append(make("strong",title),make("small",info));
    right.append(make("strong",amount>0?"Save "+shortMoney(amount):"Try time"),make("small",value));
    b.append(left,right);
    return b;
  }
  function waitRow(s) {
    return deal("Try "+atTime(s.arrival),waitLabel(s.wait_minutes),s.savings_cad,
      s.estimated_total_cad===0?"No meter fee":shortMoney(s.estimated_total_cad)+" total",
      ()=>tryArrival(s.arrival,r.id),"wait");
  }
  if (steps.length) {
    deck.append(make("h3","Arrive later here"));
    // First real saving, a shorter wait and the lowest total. Keep the
    // remaining valid starts one tap away, in chronological order.
    const halfway=quickWait(r);
    const featured=new Set([steps[0],halfway,steps.at(-1)]);
    if (steps.length>3 && steps.at(-1).wait_minutes-steps.at(-2).wait_minutes<=15) featured.add(steps.at(-2));
    const featuredRows=make("div",undefined,"save-list");
    const fill=all=>{
      featuredRows.replaceChildren(...steps.filter(s=>all || featured.has(s)).map(waitRow));
    };
    fill(false);
    deck.append(featuredRows);
    if (steps.some(s=>!featured.has(s))) {
      const expand=action("Show all cheaper times",()=>{
        const open=expand.getAttribute("aria-expanded")!=="true";
        fill(open);
        expand.textContent=open?"Show fewer times":"Show all cheaper times";
        expand.setAttribute("aria-expanded",String(open));
      },"link");
      expand.setAttribute("aria-expanded","false");
      deck.append(expand);
    }
  }
  if (r?.cheaper_spots?.length) {
    deck.append(make("h3","Park nearby at "+clock(earliest)));
    for (const spot of r.cheaper_spots) {
      deck.append(deal(shortAddress(spot),walkChange(r,spot),spot.savings_cad,
        shortMoney(spot.estimated_total_cad)+(spot.event_sensitive?" regular":" total"),
        ()=>tryArrival(earliest,spot.id),"spot"));
    }
  }
  if (nearby) {
    deck.append(make("h3","Try "+atTime(nearby.arrival)+(nearby.same?" here":" nearby")),
      deal(nearby.address?shortAddress(nearby):"Nearby meters",waitLabel(nearby.wait_minutes)+
        (nearby.walk_minutes!=null?" · "+nearby.walk_minutes+" min walk":""),
        nearby.savings_cad,"No meter fee",()=>tryArrival(nearby.arrival,nearby.id),"nearby"));
  }
  if (!steps.length && !nearby && !r?.cheaper_spots?.length) {
    line(deck,"",r?.status==="waived"?"This stay already has no meter fee.":
      canCompare(r)?"No lower price found for these times and spots. Try another date or time.":
      "There’s no confirmed total to compare. Try another arrival time.");
  }
  if (trip.previousTime) deck.append(action("Undo last change",()=>{$("panel").close();undoArrival();}));
  line(deck,"","Estimates cover the same length of stay. Check posted signs and event rates.");
  content.append(deck);
}
function showTiming() {
  timing.replaceChildren();
  const r=selected(), later=r?.later, nearby=elsewhere(r), other=r?.cheaper_spots?.[0];
  const primary=make("div",undefined,"main-deal");
  function offer(title,detail,control) {
    const copy=make("div",undefined,"time-offer");
    copy.append(make("strong",title),make("span",detail));
    primary.append(copy,control);
  }
  if (trip.previousTime) {
    const day=trip.previousTime.arrival.slice(0,10)!==trip.data.arrival.slice(0,10)?tripDay(trip.data.arrival)+" · ":"";
    const message=trip.previousTime.arrival!==trip.data.arrival?"Arrival · "+day+clock(trip.data.arrival):
      trip.previousTime.duration!==trip.data.duration_minutes?"Stay · "+howLong(trip.data.duration_minutes):"Parking changed";
    const undo=action("Undo",undoArrival,"undo-deal");
    undo.setAttribute("aria-label","Undo change and return to "+clock(trip.previousTime.arrival));
    const line=make("div",undefined,"save-undo");
    line.append(make("span",message),undo);
    timing.append(line);
  }
  if (later?.savings_cad>0) {
    offer("Save "+shortMoney(later.savings_cad)+" here",waitLabel(later.wait_minutes)+" · "+
      (later.estimated_total_cad===0?"No meter fee":shortMoney(later.estimated_total_cad)+" total"),
      rateButton("Try "+atTime(later.arrival),later.arrival,r.id));
  } else if (nearby) {
    const where=nearby.same?" here":" nearby";
    offer((nearby.savings_cad?"Save "+shortMoney(nearby.savings_cad):"No meter fee")+where,
      waitLabel(nearby.wait_minutes)+(nearby.address?" · "+shortAddress(nearby):""),
      rateButton("Try "+atTime(nearby.arrival),nearby.arrival,nearby.id));
  } else if (other) {
    offer("Save "+shortMoney(other.savings_cad)+" nearby",shortAddress(other)+" · "+other.walk_minutes+" min walk",
      action("Show spot",()=>tryArrival(trip.data.arrival,other.id),"try"));
  }
  // Keep a quick low-cost start. Long waits retain the destination, timing
  // and cost context in Ways to save without crowding the selected card.
  const alternative=later?.savings_cad>0?later:nearby;
  const condensed=primary.childElementCount && alternative?.wait_minutes>60;
  if (primary.childElementCount && !condensed) timing.append(primary);
  const bar=make("div",undefined,"save-tools"), quick=quickWait(r);
  if (condensed) {
    const button=primary.querySelector("button");
    const [title,description]=primary.querySelector(".time-offer").children;
    button.title=title.textContent+" · "+description.textContent;
    const place=alternative===nearby && !nearby.same?" nearby":" here";
    button.textContent=atTime(alternative.arrival)+place+
      (alternative.savings_cad?" · Save "+shortMoney(alternative.savings_cad):" · No fee");
    button.setAttribute("aria-label","Try "+button.textContent+". "+description.textContent);
    button.className="short-wait";
    bar.append(button);
  } else if (quick) {
    bar.append(action(atTime(quick.arrival)+" · Save "+shortMoney(quick.savings_cad),
      ()=>tryArrival(quick.arrival,r.id),"short-wait"));
  } else if (!primary.childElementCount && !trip.previousTime) {
    if (r?.alternatives?.length) bar.append(action("Compare times",compareArrivals,"short-wait"));
  }
  const more=action("Ways to save",showSavings,"ways");
  more.setAttribute("aria-haspopup","dialog");
  bar.append(more);
  timing.append(bar);
  timing.hidden=!notes.hidden || !r;
}
function priceChart(r) {
  const group=make("details",undefined,"chart");
  group.append(make("summary","Compare arrival times"));
  const points=r.alternatives, totals=points.map(p=>p.total).filter(Number.isFinite);
  if(!totals.length){line(group,"","No supported price for these starts.");return group;}
  const lowest=Math.min(...totals), highest=Math.max(1,...totals);
  line(group,"Same location",trip.data.duration_minutes+" min · lowest estimate "+money(lowest)+(r.tax_extra?" + tax":""));
  for (const p of points) {
    const available=Number.isFinite(p.total), chosen=!p.offset;
    const b=action("",()=>{if($("panel").open)$("panel").close();tryArrival(p.arrival,r.id);},"bar-row");
    const bar=make("meter");
    bar.max=highest; bar.value=p.total??0; bar.setAttribute("aria-label","Relative cost");
    b.disabled=chosen||!available;
    b.classList.toggle("lowest",p.total===lowest); b.classList.toggle("chosen",chosen);
    const day=p.arrival.slice(0,10)!==trip.data.arrival.slice(0,10)?p.arrival.slice(5,10)+" ":"";
    b.append(make("span",day+clock(p.arrival)+(chosen?" · selected":"")+(p.boundary?" *":"")),bar,
      make("b",available?money(p.total):"—"));
    group.append(b);
  }
  line(group,"","Select a time to search again. * Listed band starts. A dash means the price or stay needs confirmation or falls outside filters.");
  return group;
}
function compareArrivals(){
    if(!selected())return;
    const body=panel("Compare arrival times");
    line(body,"",shortAddress(selected()));
    const chart=priceChart(selected());chart.open=true;chart.querySelector("summary").hidden=true;body.append(chart);
}

export { compareArrivals, priceChart, rateButton, showSavings, showTiming };
