(() => { "use strict";
/* Public trip share: GET /api/ops/share/<token>/ (no login). */
const $=id=>document.getElementById(id);

async function csrf(){const r=await fetch("/api/auth/csrf/",{credentials:"same-origin"});if(!r.ok)throw new Error("Could not load security token.");return (await r.json()).csrfToken;}
async function api(path,options={}){const headers={Accept:"application/json"};if(options.body)headers["Content-Type"]="application/json";if((options.method||"GET")!=="GET")headers["X-CSRFToken"]=await csrf();const r=await fetch(path,{credentials:"same-origin",cache:"no-store",...options,headers});const data=await r.json().catch(()=>({}));if(!r.ok)throw new Error(data.error||`Request failed (${r.status})`);return data;}
const el=(tag,cls,txt)=>{const n=document.createElement(tag);if(cls)n.className=cls;if(txt!==undefined&&txt!==null)n.textContent=txt;return n;};
const money=k=>Number.isFinite(k)?new Intl.NumberFormat("en-NG",{style:"currency",currency:"NGN"}).format(k/100):"—";
const when=v=>v?new Date(v).toLocaleString("en-NG",{dateStyle:"medium",timeStyle:"short"}):"—";
const listOf=(d,...keys)=>{for(const k of keys)if(Array.isArray(d&&d[k]))return d[k];return Array.isArray(d)?d:[];};

const token=new URLSearchParams(location.search).get("token");
const STATUS={requested:"Ride requested",searching:"Finding a driver",assigned:"Driver assigned",
 arriving:"Driver on the way",arrived:"Driver arrived at pickup",started:"Trip in progress",
 completed:"Trip completed",cancelled:"Trip cancelled"};
async function load(){const view=$("share-view");
 if(!token){view.replaceChildren(el("div","empty","This share link is missing its token."));return false;}
 try{const data=await api(`/api/ops/share/${encodeURIComponent(token)}/`);const t=data.trip||data.ride||data;
  const c=el("article","card");const top=el("div","item-top");
  top.append(el("strong",null,STATUS[t.status]||t.status||"Trip"),el("span","pill",t.category||"Ride"));
  c.append(top,el("div","route",`${t.pickup||t.pickup_label||"Pickup"} → ${t.destination||t.destination_label||"Destination"}`));
  const rows=[["Driver",t.driver_name||(t.driver&&(t.driver.first_name||t.driver.name||t.driver.username))],
   ["Vehicle",t.vehicle],["Plate",t.plate_number||(t.driver&&t.driver.plate_number)],
   ["Driver location updated",t.driver_location?when(t.driver_location.updated_at):null],
   ["Fare",Number.isFinite(t.fare_kobo??t.final_fare_kobo??t.agreed_fare_kobo??t.estimated_fare_kobo)
     ?money(t.fare_kobo??t.final_fare_kobo??t.agreed_fare_kobo??t.estimated_fare_kobo):null],
   ["Started",t.started_at?when(t.started_at):null],["Updated",t.updated_at?when(t.updated_at):null]]
   .filter(([,v])=>v);
  rows.forEach(([k,v])=>{const row=el("div","row");row.append(el("span",null,k),el("strong",null,v));c.append(row);});
  view.replaceChildren(c);
  return !["completed","cancelled"].includes(t.status);
 }catch(e){view.replaceChildren(el("div","empty",
   `This share link is not available: ${e.message}. It may have expired or been revoked.`));return false;}}
(async()=>{let live=await load();
 const timer=setInterval(async()=>{live=await load();if(!live)clearInterval(timer);},10000);})();
})();
