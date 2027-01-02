import { shortAddress, stamp } from "./format.js";
import { validTimestamp } from "./personal.js";
import { store } from "./storage.js";
import { action, field, line, make, panel } from "./ui.js";

const categories={
  available:"Parking available",full:"Parking full",leaving:"Leaving soon",price:"Incorrect price",
  location:"Incorrect location",closed:"Temporary closure",restriction:"New restriction",
  meter:"Meter out of service",hours:"Incorrect hours",clearance:"Incorrect clearance"
};
function reports(){
  const entries=store.get("reports",[],list=>Array.isArray(list)&&list.every(r=>r &&
    typeof r.id==="string" && Object.hasOwn(categories,r.category) && validTimestamp(r.time) &&
    validTimestamp(r.expires) && typeof r.label==="string" && typeof r.note==="string" &&
    ["unverified","reviewed"].includes(r.status)));
  const current=entries.filter(r=>r.expires>Date.now());
  if (current.length!==entries.length)store.set("reports",current);
  return current;
}
function reportForm(r){
  const c=panel("Report parking conditions");
  line(c,"",shortAddress(r));
  line(c,"","Private to this browser. Reports expire automatically and never change published estimates or vacancy predictions.");
  const label=make("label","What did you observe?");
  const category=make("select"); category.id="report-category";
  for(const [value,name] of Object.entries(categories)){
    const opt=make("option",name);opt.value=value;category.append(opt);
  }
  label.append(category);c.append(label);
  const note=field(c,"Optional detail · no personal information","report-detail","","text",120);
  const warning=make("p"); warning.setAttribute("role","alert");c.append(warning);
  c.append(action("Save local report",()=>{
    const list=reports(),cat=category.value,now=Date.now();
    if(!Object.hasOwn(categories,cat)||note.value.length>120||!r.id)return;
    if(list.some(item=>item.id===r.id && item.category===cat && now-item.time<300000)){
      warning.textContent="You already reported this within five minutes.";return;
    }
    if(list.filter(item=>now-item.time<60000).length>=5){
      warning.textContent="Five reports in one minute. Please wait.";return;
    }
    const ttl=["available","full","leaving"].includes(cat)?15:1440;
    if(store.set("reports",[{id:r.id,label:shortAddress(r),category:cat,time:now,expires:now+ttl*60000,
      note:note.value.trim(),status:"unverified"},...list].slice(0,100)))reviewReports();
  },"primary"));
}
function reviewReports(){
  const c=panel("Local reports"),items=reports();
  line(c,"","Visible only on this device. A personal review does not verify a rate or parking availability.");
  if(!items.length)line(c,"","No active reports. Open parking details and choose Report.");
  items.forEach(item=>{
    c.append(make("h3",categories[item.category]+" · "+item.label));
    line(c,item.status,stamp(item.time)+" · expires "+stamp(item.expires));
    line(c,"",item.note);
    const buttons=make("div",undefined,"actions");
    if(item.status==="unverified")buttons.append(action("Mark reviewed",()=>{
      item.status="reviewed";store.set("reports",items);reviewReports();
    }));
    buttons.append(action("Remove",()=>{store.set("reports",items.filter(r=>r!==item));reviewReports();}));
    c.append(buttons);
  });
}

export { reportForm, reviewReports };
