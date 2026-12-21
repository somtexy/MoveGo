"use strict";
/* Real history: GET /api/rides/history/; receipt+rating via ops API. */
(() => {
const $=id=>document.getElementById(id);const list=$("trip-list"),detail=$("detail");
let filter="all",rides=[],selected=null,selectedStars=0;

async function csrf(){const r=await fetch("/api/auth/csrf/",{credentials:"same-origin"});if(!r.ok)throw new Error("Could not load security token.");return (await r.json()).csrfToken;}
async function api(path,options={}){const headers={Accept:"application/json"};if(options.body)headers["Content-Type"]="application/json";if((options.method||"GET")!=="GET")headers["X-CSRFToken"]=await csrf();const r=await fetch(path,{credentials:"same-origin",cache:"no-store",...options,headers});const data=await r.json().catch(()=>({}));if(!r.ok)throw new Error(data.error||`Request failed (${r.status})`);return data;}
const el=(tag,cls,txt)=>{const n=document.createElement(tag);if(cls)n.className=cls;if(txt!==undefined&&txt!==null)n.textContent=txt;return n;};
const money=k=>Number.isFinite(k)?new Intl.NumberFormat("en-NG",{style:"currency",currency:"NGN"}).format(k/100):"—";
const when=v=>v?new Date(v).toLocaleString("en-NG",{dateStyle:"medium",timeStyle:"short"}):"—";
const listOf=(d,...keys)=>{for(const k of keys)if(Array.isArray(d&&d[k]))return d[k];return Array.isArray(d)?d:[];};

const fareOf=r=>r.final_fare_kobo??r.agreed_fare_kobo??r.estimated_fare_kobo;
function render(){list.replaceChildren();detail.hidden=true;const view=rides.filter(r=>filter==="all"||r.status===filter);
 if(!view.length){const e=el("div","empty");e.append(el("div","symbol","🚘"),el("h3",null,filter==="all"?"No trips yet":`No ${filter} trips`),el("p",null,filter==="all"?"Your real MoveGo trips will appear here after you book a ride.":"No trips with this status yet."));list.append(e);return;}
 for(const ride of view){const btn=el("button","history-item");btn.type="button";btn.setAttribute("aria-label",`View trip ${ride.id} details`);
  const top=el("div","item-top");top.append(el("span","date",when(ride.created_at)),el("strong","fare",money(fareOf(ride))));
  const route=el("div","route"),dots=el("div","dots"),stops=el("div","stops");dots.append(el("span"));
  stops.append(el("strong",null,ride.pickup||"Pickup"),el("strong",null,ride.destination||"Destination"));route.append(dots,stops);
  const bottom=el("div","item-bottom");bottom.append(el("span",null,ride.category||"Ride"),el("span","status",ride.status||""));
  btn.append(top,route,bottom);btn.addEventListener("click",()=>openDetail(ride));list.append(btn);}}
function line(label,value){const row=el("div","detail-line");row.append(el("span",null,label),el("strong",null,value??"—"));return row;}
async function openDetail(ride){selected=ride;selectedStars=0;detail.hidden=false;const content=$("detail-content");
 content.replaceChildren(line("Trip reference",`#${ride.id}`),line("Date",when(ride.created_at)),line("Pickup",ride.pickup),line("Destination",ride.destination),line("Ride category",ride.category),line("Status",ride.status),line("Fare",money(fareOf(ride))));
 $("copy-status").textContent="Loading receipt…";detail.scrollIntoView({behavior:"smooth",block:"start"});
 try{let data;try{data=await api(`/api/ops/rides/${encodeURIComponent(ride.id)}/receipt/`,{method:"POST",body:"{}"});}catch(e){if(!/405/.test(e.message))throw e;data=await api(`/api/ops/rides/${encodeURIComponent(ride.id)}/receipt/`);}const rc=data.receipt||data;selected.receipt=rc;
  const rows=[["Payment method",rc.method||rc.payment_method],["Payment status",rc.payment_status||rc.status],["Fare",money(rc.fare_kobo??rc.amount_kobo??fareOf(ride))],["Driver",rc.driver_name||(rc.driver&&(rc.driver.name||rc.driver.username))],["Vehicle / plate",[rc.vehicle,rc.plate_number].filter(Boolean).join(" · ")||null],["Completed",rc.completed_at?when(rc.completed_at):null]].filter(([,v])=>v);
  for(const [k,v] of rows)content.append(line(k,v));$("copy-status").textContent="";
 }catch(e){$("copy-status").textContent=`Receipt unavailable: ${e.message}`;}
 if(ride.status==="completed")renderRating(content,ride);
 const help=el("a","outline","Get help with this trip");help.href=`help.html?ride_id=${encodeURIComponent(ride.id)}`;
 help.style.cssText="display:block;text-align:center;text-decoration:none";content.append(help);}
function renderRating(content,ride){const wrap=el("div");wrap.style.marginTop="16px";wrap.append(el("strong",null,"Rate your driver"));
 const stars=el("div");stars.setAttribute("role","radiogroup");stars.setAttribute("aria-label","Star rating");const buttons=[];
 for(let i=1;i<=5;i++){const b=el("button",null,"☆");b.type="button";b.setAttribute("aria-label",`${i} star${i>1?"s":""}`);
  b.style.cssText="background:none;border:0;font-size:30px;cursor:pointer;color:#16824a;padding:2px";
  b.addEventListener("click",()=>{selectedStars=i;buttons.forEach((x,j)=>x.textContent=j<i?"★":"☆");});buttons.push(b);stars.append(b);}
 const comment=document.createElement("input");comment.placeholder="Comment (optional)";comment.maxLength=500;
 comment.style.cssText="width:100%;margin-top:8px;padding:12px;border:1px solid var(--line,#ddd);border-radius:12px;background:transparent;color:inherit;box-sizing:border-box";
 const submit=el("button","outline","Submit rating");submit.type="button";const msg=el("p");msg.setAttribute("aria-live","polite");
 submit.addEventListener("click",async()=>{if(!selectedStars){msg.textContent="Choose a star rating first.";return;}submit.disabled=true;
  try{await api(`/api/ops/rides/${encodeURIComponent(ride.id)}/rate/`,{method:"POST",body:JSON.stringify({stars:selectedStars,comment:comment.value.trim()})});
   msg.textContent="Thanks — your rating was saved.";submit.textContent="Rating saved";}
  catch(e){msg.textContent=e.message;submit.disabled=false;}});
 wrap.append(stars,comment,submit,msg);content.append(wrap);}
document.querySelectorAll("[data-filter]").forEach(btn=>btn.addEventListener("click",()=>{filter=btn.dataset.filter;
 document.querySelectorAll("[data-filter]").forEach(b=>{const a=b===btn;b.classList.toggle("active",a);b.setAttribute("aria-pressed",String(a));});render();}));
$("close-detail").addEventListener("click",()=>{detail.hidden=true;selected=null;});
$("copy-receipt").addEventListener("click",async()=>{if(!selected)return;const rc=selected.receipt||{};
 const text=["MOVEGO RECEIPT",`Reference: #${selected.id}`,`Date: ${when(selected.created_at)}`,`Pickup: ${selected.pickup}`,`Destination: ${selected.destination}`,`Category: ${selected.category}`,`Fare: ${money(rc.fare_kobo??rc.amount_kobo??fareOf(selected))}`,`Payment: ${rc.method||rc.payment_method||"—"} (${rc.payment_status||selected.status})`].join("\n");
 try{await navigator.clipboard.writeText(text);$("copy-status").textContent="Receipt copied.";}
 catch{$("copy-status").textContent="Clipboard access unavailable.";}});
(async()=>{list.append(el("div","empty","Loading your trips…"));
 try{const data=await api("/api/rides/history/");rides=listOf(data,"rides","results");render();}
 catch(e){list.replaceChildren();const empty=el("div","empty");empty.append(el("h3",null,"Could not load trips"),el("p",null,e.message));list.append(empty);}})();
})();
