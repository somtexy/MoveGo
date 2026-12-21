(() => { "use strict";
/* Staff ops console: /api/ops/admin/... */
const $=id=>document.getElementById(id);

async function csrf(){const r=await fetch("/api/auth/csrf/",{credentials:"same-origin"});if(!r.ok)throw new Error("Could not load security token.");return (await r.json()).csrfToken;}
async function api(path,options={}){const headers={Accept:"application/json"};if(options.body)headers["Content-Type"]="application/json";if((options.method||"GET")!=="GET")headers["X-CSRFToken"]=await csrf();const r=await fetch(path,{credentials:"same-origin",cache:"no-store",...options,headers});const data=await r.json().catch(()=>({}));if(!r.ok)throw new Error(data.error||`Request failed (${r.status})`);return data;}
const el=(tag,cls,txt)=>{const n=document.createElement(tag);if(cls)n.className=cls;if(txt!==undefined&&txt!==null)n.textContent=txt;return n;};
const money=k=>Number.isFinite(k)?new Intl.NumberFormat("en-NG",{style:"currency",currency:"NGN"}).format(k/100):"—";
const when=v=>v?new Date(v).toLocaleString("en-NG",{dateStyle:"medium",timeStyle:"short"}):"—";
const listOf=(d,...keys)=>{for(const k of keys)if(Array.isArray(d&&d[k]))return d[k];return Array.isArray(d)?d:[];};

const msg=t=>{$("message").textContent=t;};
const userName=u=>u?(u.username||u.email||`#${u.id}`):"—";
function table(headers,rows){if(!rows.length)return el("div","empty","Nothing here.");
 const t=el("table");const thead=el("thead");const hr=el("tr");
 headers.forEach(h=>hr.append(el("th",null,h)));thead.append(hr);t.append(thead);
 const tb=el("tbody");rows.forEach(cells=>{const tr=el("tr");
  cells.forEach(c=>{const td=el("td");if(c instanceof Node)td.append(c);else td.textContent=c??"—";tr.append(td);});
  tb.append(tr);});t.append(tb);return t;}
function btn(label,cls,fn){const b=el("button",`mini ${cls}`,label);b.type="button";
 b.addEventListener("click",async()=>{b.disabled=true;try{await fn();}catch(e){msg(e.message);b.disabled=false;}});return b;}
async function post(path,payload){const data=await api(path,{method:"POST",body:JSON.stringify(payload||{})});msg("Saved.");return data;}

async function loadOverview(){const d=await api("/api/ops/admin/overview/");const rev=d.revenue||{};
 const stats=[[d.users_total,"Users"],[d.passengers,"Passengers"],[d.drivers,"Drivers"],
  [d.drivers_pending_kyc,"Drivers pending KYC",d.drivers_pending_kyc>0],
  [d.rides_total,"Rides total"],[d.scheduled_upcoming,"Scheduled upcoming"],
  [d.open_sos,"Open SOS",d.open_sos>0],[d.open_support,"Open support",d.open_support>0],
  [d.pending_payouts,`Pending payouts (${money(d.pending_payouts_kobo)})`,d.pending_payouts>0],
  [money(rev.settled_commission_kobo),`Settled commission (${rev.settled_rides||0} rides)`],
  [money(rev.settled_fare_kobo),"Settled fares"]];
 $("stats").replaceChildren(...stats.map(([num,lbl,alert])=>{const s=el("div","stat"+(alert?" alert":""));
  s.append(el("div","num",String(num??"—")),el("div","lbl",lbl));return s;}));
 const by=d.rides_by_status||{};
 $("rides-by-status").replaceChildren(table(["Status","Rides"],Object.entries(by).map(([k,v])=>[k,String(v)])));}
async function loadRides(){const status=$("ride-status").value;
 const d=await api(`/api/ops/admin/rides/${status?`?status=${encodeURIComponent(status)}`:""}`);
 $("rides-list").replaceChildren(table(["#","Status","Route","Passenger","Driver","Fare","Created"],
  listOf(d,"rides").map(r=>[String(r.id),r.status,`${r.pickup} → ${r.destination} (${r.category})`,
   userName(r.passenger),userName(r.driver),money(r.final_fare_kobo??r.agreed_fare_kobo??r.estimated_fare_kobo),when(r.created_at)])));}
async function loadDrivers(){const d=await api("/api/ops/admin/drivers/");
 $("drivers-list").replaceChildren(table(["Driver","Vehicle","Plate","Licence","NIN","Docs","Status","Review"],
  listOf(d,"drivers").map(p=>{const actions=el("span");
   if(p.review_status!=="approved")actions.append(btn("Approve","ok",async()=>{
    await post(`/api/ops/admin/drivers/${p.id}/review/`,{decision:"approve"});loadDrivers();loadOverview();})," ");
   if(p.review_status!=="rejected")actions.append(btn("Reject","no",async()=>{
    const note=prompt("Reason for rejection (sent to driver):","")??"";
    await post(`/api/ops/admin/drivers/${p.id}/review/`,{decision:"reject",note});loadDrivers();loadOverview();}));
   return [`${p.full_name||userName(p.user)} (${p.phone||"no phone"})`,
    `${p.vehicle_color} ${p.vehicle_make} ${p.vehicle_model}`,p.plate_number,p.license_number,
    p.nin_last4?`…${p.nin_last4}`:"—",
    [p.has_nin_document?"NIN":null,p.has_license_photo?"licence":null,p.has_selfie_photo?"selfie":null].filter(Boolean).join(", ")||"none",
    p.review_status+(p.is_online?" · online":""),actions];})));}
async function loadPayouts(){const d=await api("/api/ops/admin/payouts/");
 $("payouts-list").replaceChildren(table(["#","Driver","Amount","Wallet","Bank","Status","Review"],
  listOf(d,"payouts").map(p=>{const actions=el("span");
   if(p.status==="pending"){actions.append(btn("Approve (debit wallet)","ok",async()=>{
     if(!confirm(`Approve ${money(p.amount_kobo)} payout to ${p.bank_name} ${p.bank_account_number}? This debits the driver wallet.`))return;
     await post(`/api/ops/admin/payouts/${p.id}/review/`,{decision:"approve"});loadPayouts();loadOverview();})," ",
    btn("Reject","no",async()=>{const note=prompt("Reason for rejection (sent to driver):","")??"";
     await post(`/api/ops/admin/payouts/${p.id}/review/`,{decision:"reject",note});loadPayouts();loadOverview();}));}
   return [String(p.id),userName(p.driver),money(p.amount_kobo),money(p.wallet_balance_kobo),
    `${p.bank_name} · ${p.bank_account_number} · ${p.bank_account_name}`,
    p.status+(p.review_note?` — ${p.review_note}`:""),actions];})));}
async function loadSupport(){const d=await api("/api/ops/admin/support/");const list=$("support-list");
 const tickets=listOf(d,"tickets");
 if(!tickets.length){list.replaceChildren(el("div","empty","No support tickets."));return;}
 list.replaceChildren(...tickets.map(t=>{const c=el("article","card");const top=el("div","item-top");
  top.append(el("strong",null,t.subject),el("span","pill",t.status));
  c.append(top,el("p","muted",`${userName(t.user)} · ${t.category}${t.ride_id?` · trip #${t.ride_id}`:""} · ${when(t.created_at)}`),
   el("p",null,t.details));
  if(t.admin_reply)c.append(el("p","muted",`Your reply: ${t.admin_reply}`));
  const reply=document.createElement("textarea");reply.className="reply";reply.placeholder="Reply to user…";reply.maxLength=4000;
  const actions=el("div","actions");
  actions.append(btn("Send reply","ok",async()=>{if(!reply.value.trim()){msg("Write a reply first.");return;}
    await post(`/api/ops/admin/support/${t.id}/reply/`,{reply:reply.value.trim()});loadSupport();loadOverview();}),
   btn("Close ticket","ghost",async()=>{
    await post(`/api/ops/admin/support/${t.id}/reply/`,{status:"closed",reply:reply.value.trim()});loadSupport();loadOverview();}));
  c.append(reply,actions);return c;}));}
const naira=k=>Number.isFinite(k)?k/100:"";
async function loadTariffs(){const d=await api("/api/ops/admin/tariffs/");
 $("tariffs-list").replaceChildren(table(["Category","Base","Per km","Per min","Minimum","Active"],
  listOf(d,"tariffs").map(t=>[t.category,money(t.base_kobo),money(t.per_km_kobo),money(t.per_min_kobo),money(t.minimum_kobo),t.is_active?"yes":"no"])));
 const c=(await api("/api/ops/admin/config/")).config||{};
 $("c-commission").value=c.commission_bps/100;$("c-cancel-bps").value=c.cancellation_fee_bps/100;
 $("c-cancel-cap").value=naira(c.cancellation_fee_cap_kobo);$("c-cancel-window").value=c.cancellation_free_window_s;
 $("c-noshow-wait").value=c.no_show_wait_s;$("c-noshow-fee").value=naira(c.no_show_fee_kobo);
 $("c-sched-free").value=c.scheduled_cancel_free_hours;$("c-min-payout").value=naira(c.min_payout_kobo);}
async function loadSos(){const d=await api("/api/ops/admin/sos/");
 $("sos-list").replaceChildren(table(["#","Raised by","Trip","Location","Note","Status",""],
  listOf(d,"sos_alerts","sos").map(s=>[String(s.id),userName(s.raised_by),s.ride_id?`#${s.ride_id}`:"—",
   s.latitude!=null?`${s.latitude}, ${s.longitude}`:"not shared",s.note||"—",
   `${s.status} · ${when(s.created_at)}`,
   s.status==="open"?btn("Resolve","ok",async()=>{
    await post(`/api/ops/admin/sos/${s.id}/resolve/`,{});loadSos();loadOverview();}):""])));}
async function loadScheduled(){const d=await api("/api/ops/admin/scheduled/");
 $("scheduled-list").replaceChildren(table(["#","When","Route","Passenger","Driver","Fare","Status"],
  listOf(d,"scheduled_rides","scheduled").map(s=>[String(s.id),when(s.scheduled_for),
   `${s.pickup} → ${s.destination} (${s.category})`,userName(s.passenger),userName(s.driver),
   money(s.estimated_fare_kobo??s.passenger_offer_kobo),s.status])));}
const LOADERS={overview:loadOverview,rides:loadRides,drivers:loadDrivers,payouts:loadPayouts,
 support:loadSupport,tariffs:loadTariffs,sos:loadSos,scheduled:loadScheduled};
document.querySelectorAll("#tabs [data-panel]").forEach(b=>b.addEventListener("click",()=>{
 document.querySelectorAll("#tabs [data-panel]").forEach(x=>x.classList.toggle("active",x===b));
 document.querySelectorAll("section.panel").forEach(p=>p.classList.toggle("active",p.id===`panel-${b.dataset.panel}`));
 LOADERS[b.dataset.panel]().catch(e=>msg(e.message));}));
$("ride-status").addEventListener("change",()=>loadRides().catch(e=>msg(e.message)));
$("tariff-form").addEventListener("submit",async e=>{e.preventDefault();
 const k=id=>Math.round(Number($(id).value)*100);
 try{await post("/api/ops/admin/tariffs/",{category:$("t-category").value.trim(),base_kobo:k("t-base"),
  per_km_kobo:k("t-perkm"),per_min_kobo:k("t-permin"),minimum_kobo:k("t-min"),is_active:true});
  e.target.reset();loadTariffs();}catch(err){msg(err.message);}});
$("config-form").addEventListener("submit",async e=>{e.preventDefault();
 const bps=id=>Math.round(Number($(id).value)*100),k=id=>Math.round(Number($(id).value)*100),
  int=id=>Math.round(Number($(id).value));
 try{await post("/api/ops/admin/config/",{commission_bps:bps("c-commission"),
  cancellation_fee_bps:bps("c-cancel-bps"),cancellation_fee_cap_kobo:k("c-cancel-cap"),
  cancellation_free_window_s:int("c-cancel-window"),no_show_wait_s:int("c-noshow-wait"),
  no_show_fee_kobo:k("c-noshow-fee"),scheduled_cancel_free_hours:int("c-sched-free"),
  min_payout_kobo:k("c-min-payout")});}catch(err){msg(err.message);}});
loadOverview().catch(e=>msg(`Could not load console: ${e.message} (staff account required)`));
})();
