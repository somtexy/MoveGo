(() => { "use strict";
/* Driver board: GET /api/ops/scheduled/board/, claim/unclaim; mine via GET /api/ops/scheduled/. */
const $=id=>document.getElementById(id);let view="board";
const CACHE="movego_claimed_scheduled_v1";
const cached=()=>{try{const v=JSON.parse(localStorage.getItem(CACHE)||"[]");return Array.isArray(v)?v:[];}catch(_){return[];}};
const saveCache=items=>{try{localStorage.setItem(CACHE,JSON.stringify(items.slice(0,50)));}catch(_){}};

async function csrf(){const r=await fetch("/api/auth/csrf/",{credentials:"same-origin"});if(!r.ok)throw new Error("Could not load security token.");return (await r.json()).csrfToken;}
async function api(path,options={}){const headers={Accept:"application/json"};if(options.body)headers["Content-Type"]="application/json";if((options.method||"GET")!=="GET")headers["X-CSRFToken"]=await csrf();const r=await fetch(path,{credentials:"same-origin",cache:"no-store",...options,headers});const data=await r.json().catch(()=>({}));if(!r.ok)throw new Error(data.error||`Request failed (${r.status})`);return data;}
const el=(tag,cls,txt)=>{const n=document.createElement(tag);if(cls)n.className=cls;if(txt!==undefined&&txt!==null)n.textContent=txt;return n;};
const money=k=>Number.isFinite(k)?new Intl.NumberFormat("en-NG",{style:"currency",currency:"NGN"}).format(k/100):"—";
const when=v=>v?new Date(v).toLocaleString("en-NG",{dateStyle:"medium",timeStyle:"short"}):"—";
const listOf=(d,...keys)=>{for(const k of keys)if(Array.isArray(d&&d[k]))return d[k];return Array.isArray(d)?d:[];};

function card(s,mine){const c=el("article","card");const top=el("div","item-top");
 top.append(el("strong",null,when(s.scheduled_for)),el("span","pill",s.status||"scheduled"));
 const fare=s.estimated_fare_kobo?money(s.estimated_fare_kobo)
  :s.passenger_offer_kobo?`Passenger offer ${money(s.passenger_offer_kobo)}`:"Fare at activation";
 c.append(top,el("div","route",`${s.pickup||s.pickup_label||"Pickup"} → ${s.destination||s.destination_label||"Destination"}`),
  el("p","muted",[s.category,s.fare_mode==="bidding"?"Offer your price":"Fixed fare",fare].filter(Boolean).join(" · ")));
 const actions=el("div","actions");
 if(!mine&&s.status==="scheduled"){const claim=el("button","primary","Claim this ride");claim.type="button";
  claim.addEventListener("click",async()=>{claim.disabled=true;
   try{const data=await api(`/api/ops/scheduled/${encodeURIComponent(s.id)}/claim/`,{method:"POST",body:"{}"});
    const claimed=data.scheduled_ride||{...s,status:"driver_claimed"};
    saveCache([claimed,...cached().filter(x=>x.id!==s.id)]);
    $("message").textContent="Claimed. See it under My claimed rides.";load();}
   catch(e){$("message").textContent=e.message;claim.disabled=false;}});actions.append(claim);}
 if(mine&&s.status==="driver_claimed"){const un=el("button","danger","Release claim");un.type="button";
  un.addEventListener("click",async()=>{if(!confirm("Release this scheduled ride back to the board?"))return;un.disabled=true;
   try{await api(`/api/ops/scheduled/${encodeURIComponent(s.id)}/unclaim/`,{method:"POST",body:"{}"});
    saveCache(cached().filter(x=>x.id!==s.id));load();}
   catch(e){$("message").textContent=e.message;un.disabled=false;}});actions.append(un);}
 if(actions.children.length)c.append(actions);
 return c;}
async function load(){const list=$("board-list");list.replaceChildren(el("div","empty","Loading…"));
 try{const path=view==="board"?"/api/ops/scheduled/board/":"/api/ops/scheduled/?mine=driver";
  const data=await api(path);let items=listOf(data,"scheduled_rides","board","scheduled","results");
  if(view==="mine"){items=items.filter(s=>["driver_claimed","activated"].includes(s.status));
   const seen=new Set(items.map(s=>s.id));
   items=[...items,...cached().filter(s=>!seen.has(s.id)&&["driver_claimed","activated"].includes(s.status))];}
  list.replaceChildren(...(items.length?items.map(s=>card(s,view==="mine"))
   :[el("div","empty",view==="board"?"No scheduled rides available to claim right now.":"You have not claimed any scheduled rides yet.")]));}
 catch(e){list.replaceChildren(el("div","empty",`Could not load: ${e.message}`));}}
document.querySelectorAll("[data-view]").forEach(b=>b.addEventListener("click",()=>{view=b.dataset.view;
 document.querySelectorAll("[data-view]").forEach(x=>{const a=x===b;x.classList.toggle("active",a);x.setAttribute("aria-pressed",String(a));});load();}));
load();
})();
