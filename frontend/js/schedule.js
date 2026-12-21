(() => { "use strict";
/* Scheduled rides: /api/ops/scheduled/ + cancel/reschedule. */
const $=id=>document.getElementById(id);

async function csrf(){const r=await fetch("/api/auth/csrf/",{credentials:"same-origin"});if(!r.ok)throw new Error("Could not load security token.");return (await r.json()).csrfToken;}
async function api(path,options={}){const headers={Accept:"application/json"};if(options.body)headers["Content-Type"]="application/json";if((options.method||"GET")!=="GET")headers["X-CSRFToken"]=await csrf();const r=await fetch(path,{credentials:"same-origin",cache:"no-store",...options,headers});const data=await r.json().catch(()=>({}));if(!r.ok)throw new Error(data.error||`Request failed (${r.status})`);return data;}
const el=(tag,cls,txt)=>{const n=document.createElement(tag);if(cls)n.className=cls;if(txt!==undefined&&txt!==null)n.textContent=txt;return n;};
const money=k=>Number.isFinite(k)?new Intl.NumberFormat("en-NG",{style:"currency",currency:"NGN"}).format(k/100):"—";
const when=v=>v?new Date(v).toLocaleString("en-NG",{dateStyle:"medium",timeStyle:"short"}):"—";
const listOf=(d,...keys)=>{for(const k of keys)if(Array.isArray(d&&d[k]))return d[k];return Array.isArray(d)?d:[];};

function defaultWhen(){const d=new Date();d.setDate(d.getDate()+1);d.setHours(4,0,0,0);
 const pad=n=>String(n).padStart(2,"0");
 return `${d.getFullYear()}-${pad(d.getMonth()+1)}-${pad(d.getDate())}T${pad(d.getHours())}:${pad(d.getMinutes())}`;}
$("when-input").value=defaultWhen();
$("when-input").min=new Date(Date.now()+15*60000).toISOString().slice(0,16);
function card(s){const c=el("article","card");const top=el("div","item-top");
 top.append(el("strong",null,when(s.scheduled_for)),el("span","pill",s.status||"scheduled"));
 const route=el("div","route",`${s.pickup||s.pickup_label||"Pickup"} → ${s.destination||s.destination_label||"Destination"}`);
 const meta=el("p","muted",[s.category,s.fare_mode==="bidding"?"Offer your price":"Fixed fare",
  s.estimated_fare_kobo?`Estimate ${money(s.estimated_fare_kobo)}`:null,
  s.passenger_offer_kobo?`Your offer ${money(s.passenger_offer_kobo)}`:null,
  s.driver?`Driver: ${s.driver.name||s.driver.username||"claimed"}`:null].filter(Boolean).join(" · "));
 c.append(top,route,meta);
 if(["scheduled","driver_claimed"].includes(s.status)){const actions=el("div","actions");
  const resched=el("button","secondary","Reschedule");resched.type="button";
  resched.addEventListener("click",async()=>{const input=prompt("New date & time (YYYY-MM-DDTHH:MM)",defaultWhen());if(!input)return;
   const dt=new Date(input);if(isNaN(dt)||dt<=new Date()){alert("Choose a future date and time.");return;}
   resched.disabled=true;
   try{await api(`/api/ops/scheduled/${encodeURIComponent(s.id)}/reschedule/`,{method:"POST",body:JSON.stringify({scheduled_for:dt.toISOString()})});load();}
   catch(e){alert(e.message);resched.disabled=false;}});
  const cancel=el("button","danger","Cancel");cancel.type="button";
  cancel.addEventListener("click",async()=>{if(!confirm("Cancel this scheduled ride? A fee may apply inside the free-cancellation window."))return;
   cancel.disabled=true;
   try{const data=await api(`/api/ops/scheduled/${encodeURIComponent(s.id)}/cancel/`,{method:"POST",body:"{}"});
    const fee=data.cancel_fee_kobo??(data.scheduled_ride&&data.scheduled_ride.cancel_fee_kobo);
    if(fee)alert(`Cancelled. Cancellation fee: ${money(fee)}`);load();}
   catch(e){alert(e.message);cancel.disabled=false;}});
  actions.append(resched,cancel);c.append(actions);}
 return c;}
async function load(){const list=$("scheduled-list");
 try{const data=await api("/api/ops/scheduled/");const items=listOf(data,"scheduled_rides","scheduled","results");
  list.replaceChildren(...(items.length?items.map(card):[el("div","empty","No scheduled rides yet. Book one above.")]));}
 catch(e){list.replaceChildren(el("div","empty",`Could not load scheduled rides: ${e.message}`));}}
$("schedule-form").addEventListener("submit",async e=>{e.preventDefault();const msg=$("form-message");
 const pickup=$("pickup").value.trim(),destination=$("destination").value.trim();
 const dt=new Date($("when-input").value);
 const mode=document.querySelector("[name=fare-mode]:checked").value;
 if(pickup.length<3||destination.length<3){msg.textContent="Enter pickup and destination.";return;}
 if(isNaN(dt)||dt<=new Date()){msg.textContent="Choose a future date and time.";return;}
 const payload={pickup_label:pickup,destination_label:destination,category:$("category").value,
  scheduled_for:dt.toISOString(),fare_mode:mode};
 if(mode==="bidding"){const offer=Number($("offer").value);
  if(!Number.isFinite(offer)||offer<100){msg.textContent="Enter your offer in naira (at least ₦100).";return;}
  payload.passenger_offer_kobo=Math.round(offer*100);}
 const btn=e.target.querySelector("[type=submit]");btn.disabled=true;msg.textContent="Scheduling…";
 try{await api("/api/ops/scheduled/",{method:"POST",body:JSON.stringify(payload)});
  msg.textContent=`Scheduled for ${when(dt.toISOString())}. We'll remind you before pickup.`;
  e.target.reset();$("when-input").value=defaultWhen();load();}
 catch(err){msg.textContent=err.message;}finally{btn.disabled=false;}});
load();
})();
