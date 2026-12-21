"use strict";
/* Real trip tracking: poll /api/trips/my/ (or /api/trips/<id>/ with ?ride_id=),
   PIN/chat/SOS/share/cancel via /api/ops/... No simulated progression. */
(() => {
const $=id=>document.getElementById(id);
const rideParam=new URLSearchParams(location.search).get("ride_id");
let ride=null,pollTimer=null;

async function csrf(){const r=await fetch("/api/auth/csrf/",{credentials:"same-origin"});if(!r.ok)throw new Error("Could not load security token.");return (await r.json()).csrfToken;}
async function api(path,options={}){const headers={Accept:"application/json"};if(options.body)headers["Content-Type"]="application/json";if((options.method||"GET")!=="GET")headers["X-CSRFToken"]=await csrf();const r=await fetch(path,{credentials:"same-origin",cache:"no-store",...options,headers});const data=await r.json().catch(()=>({}));if(!r.ok)throw new Error(data.error||`Request failed (${r.status})`);return data;}
const el=(tag,cls,txt)=>{const n=document.createElement(tag);if(cls)n.className=cls;if(txt!==undefined&&txt!==null)n.textContent=txt;return n;};
const money=k=>Number.isFinite(k)?new Intl.NumberFormat("en-NG",{style:"currency",currency:"NGN"}).format(k/100):"—";
const when=v=>v?new Date(v).toLocaleString("en-NG",{dateStyle:"medium",timeStyle:"short"}):"—";
const listOf=(d,...keys)=>{for(const k of keys)if(Array.isArray(d&&d[k]))return d[k];return Array.isArray(d)?d:[];};

const STAGES=[["assigned","Driver assigned","Your driver is preparing to come to you."],
 ["arriving","Driver arriving","Your driver is on the way to the pickup point."],
 ["arrived","Driver arrived","Your driver is at pickup. Check the plate, then give your pickup PIN."],
 ["started","Trip started","You're on your way. Share your trip or use SOS if you feel unsafe."],
 ["completed","Trip completed","Thanks for riding with MoveGo. See History for your receipt and to rate your driver."]];
function renderProgress(status){const idx=STAGES.findIndex(s=>s[0]===status);
 $("progress-track").style.setProperty("--pct",`${Math.max(0,idx)*25}%`);
 $("progress-steps").replaceChildren(...STAGES.map(([key,label],i)=>{
  const item=el("div","progress-step"+(i<=idx?" done":"")+(i===idx?" current":""));
  item.append(el("span","dot",i<idx?"✓":String(i+1)),el("span",null,label));return item;}));}
function driverOf(r){const d=r.driver||{};
 return {name:r.driver_name||d.name||d.full_name||d.username||null,
  vehicle:r.vehicle||d.vehicle||[d.vehicle_color,d.vehicle_make,d.vehicle_model].filter(Boolean).join(" ")||null,
  plate:r.plate_number||d.plate_number||null,
  rating:r.driver_rating??d.rating??null};}
async function loadPin(id){try{const data=await api(`/api/ops/rides/${encodeURIComponent(id)}/pin/`);
  const pin=data.pin||(data.pickup_pin&&data.pickup_pin.pin);
  if(pin)$("pickup-pin").textContent=pin;}catch(_){/* PIN endpoint may not apply yet */}}
function render(r){ride=r;const id=r.ride_id??r.id;
 const stage=STAGES.find(s=>s[0]===r.status);
 $("stage-title").textContent=stage?stage[1]:(r.status==="cancelled"?"Trip cancelled":"Finding your driver");
 $("stage-description").textContent=stage?stage[2]
  :(r.status==="cancelled"?"This trip was cancelled. You can book another ride from home."
   :"We're matching you with a driver.");
 renderProgress(r.status);
 $("pickup").textContent=r.pickup||r.pickup_label||"—";
 $("destination").textContent=r.destination||r.destination_label||"—";
 $("service").textContent=r.category||"—";
 const fare=r.final_fare_kobo??r.agreed_fare_kobo??r.estimated_fare_kobo;
 $("payment").textContent=[r.payment_method||r.method||null,Number.isFinite(fare)?money(fare):null]
  .filter(Boolean).join(" · ")||"—";
 const d=driverOf(r);
 $("driver-name").textContent=d.name||"Driver details loading…";
 $("driver-meta").textContent=d.name?"Verified MoveGo driver":"They will appear here once assigned.";
 $("driver-rating").textContent=d.rating!=null?`★ ${Number(d.rating).toFixed(1)}`:"★ —";
 $("vehicle").textContent=d.vehicle||"—";$("plate").textContent=d.plate||"—";
 $("driver-avatar").textContent=(d.name||"D").trim().charAt(0).toUpperCase();
 const active=["assigned","arriving","arrived","started"].includes(r.status);
 $("cancel-trip").hidden=!active;$("share-trip").hidden=!active;
 $("chat-section").hidden=!id||r.status==="cancelled";
 if(id&&active)loadPin(id);
 if(["completed","cancelled"].includes(r.status)&&pollTimer){clearInterval(pollTimer);pollTimer=null;}}
async function poll(){try{const data=rideParam&&/^\d+$/.test(rideParam)
   ?await api(`/api/trips/${encodeURIComponent(rideParam)}/`):await api("/api/trips/my/");
  const r=data.ride||null;
  if(!r){$("stage-title").textContent="No active trip";
   $("stage-description").textContent="You have no active trip right now. Book a ride from home.";
   renderProgress("");$("chat-section").hidden=true;$("cancel-trip").hidden=true;$("share-trip").hidden=true;return;}
  render(r);loadChat();
 }catch(e){$("stage-description").textContent=`Could not load your trip: ${e.message}`;}}
async function loadChat(){if(!ride)return;const id=ride.ride_id??ride.id;if(!id)return;
 try{const data=await api(`/api/ops/rides/${encodeURIComponent(id)}/chat/`);
  const msgs=listOf(data,"messages","chat","results");
  const box=$("chat-messages");
  box.replaceChildren(...(msgs.length?msgs.map(m=>{const row=el("div","row");
    row.append(el("span",null,m.mine||m.is_mine?"You":(m.sender_name||"Driver")),
     el("strong",null,m.body||m.message||""));return row;})
   :[el("div","empty","No messages yet. Say hello to your driver.")]));}
 catch(_){/* chat unavailable until assigned */}}
$("chat-form").addEventListener("submit",async e=>{e.preventDefault();if(!ride)return;
 const input=$("chat-input"),text=input.value.trim();if(!text)return;
 const id=ride.ride_id??ride.id;const btn=e.target.querySelector("[type=submit]");btn.disabled=true;
 try{await api(`/api/ops/rides/${encodeURIComponent(id)}/chat/`,{method:"POST",body:JSON.stringify({body:text})});
  input.value="";loadChat();}
 catch(err){$("trip-message").textContent=err.message;}finally{btn.disabled=false;}});
$("sos-trip").addEventListener("click",async()=>{
 if(!confirm("Send an SOS alert to MoveGo ops? This does not contact emergency services — call them directly if you are in danger."))return;
 const btn=$("sos-trip");btn.disabled=true;
 try{const pos=await new Promise(resolve=>{if(!navigator.geolocation)return resolve(null);
   navigator.geolocation.getCurrentPosition(p=>resolve(p.coords),()=>resolve(null),{timeout:6000});});
  const payload={note:"SOS from trip screen"};
  if(pos){payload.latitude=pos.latitude;payload.longitude=pos.longitude;}
  if(ride)payload.ride_id=ride.ride_id??ride.id;
  await api("/api/ops/sos/",{method:"POST",body:JSON.stringify(payload)});
  $("trip-message").textContent="SOS sent to MoveGo ops. Also contact emergency services directly if you are in danger.";}
 catch(e){$("trip-message").textContent=`SOS failed: ${e.message}`;}finally{btn.disabled=false;}});
$("share-trip").addEventListener("click",async()=>{if(!ride)return;const btn=$("share-trip");btn.disabled=true;
 try{const id=ride.ride_id??ride.id;
  const data=await api(`/api/ops/rides/${encodeURIComponent(id)}/share/`,{method:"POST",body:"{}"});
  const token=data.token||(data.share&&data.share.token);
  const url=data.share_url||data.url||(token?`${location.origin}/app/passenger/share.html?token=${encodeURIComponent(token)}`:null);
  if(!url)throw new Error("Share link was not returned.");
  const box=$("trip-message");box.replaceChildren();const link=el("a",null,url);link.href=url;
  box.append("Share this link: ",link);
  if(navigator.share){try{await navigator.share({title:"My MoveGo trip",url});}catch(_){}}
  else if(navigator.clipboard){try{await navigator.clipboard.writeText(url);box.append(" (copied)");}catch(_){}}}
 catch(e){$("trip-message").textContent=e.message;}finally{btn.disabled=false;}});
$("cancel-trip").addEventListener("click",async()=>{if(!ride)return;
 if(!confirm("Cancel this trip? A cancellation fee may apply depending on timing."))return;
 const btn=$("cancel-trip");btn.disabled=true;
 try{const id=ride.ride_id??ride.id;
  const data=await api(`/api/ops/rides/${encodeURIComponent(id)}/cancel/`,{method:"POST",body:JSON.stringify({reason:"Cancelled by passenger"})});
  const fee=data.fee_kobo??data.cancellation_fee_kobo;
  $("trip-message").textContent=fee?`Trip cancelled. Cancellation fee: ${money(fee)}`:"Trip cancelled.";
  poll();}
 catch(e){$("trip-message").textContent=e.message;btn.disabled=false;}});
poll();pollTimer=setInterval(poll,5000);
})();
