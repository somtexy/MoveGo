"use strict";
/* Real trip receipt + rating. No demo trip, no local-only rating. */
const $ = id => document.getElementById(id);
const money = k => k == null ? "—" : new Intl.NumberFormat("en-NG",{style:"currency",currency:"NGN"}).format(k/100);
async function csrf(){const r=await fetch("/api/auth/csrf/",{credentials:"same-origin"});return (await r.json()).csrfToken;}
async function api(path,options={}){const headers={Accept:"application/json"};if(options.body)headers["Content-Type"]="application/json";if((options.method||"GET")!=="GET")headers["X-CSRFToken"]=await csrf();const r=await fetch(path,{credentials:"same-origin",cache:"no-store",...options,headers});const d=await r.json().catch(()=>({}));if(!r.ok)throw new Error(d.error||`Request failed (${r.status})`);return d;}
const rideId = new URLSearchParams(location.search).get("ride_id") || sessionStorage.getItem("movego_active_ride_id");
let rating = 0;
const stars = [...$("stars").querySelectorAll("button")];
function setRating(v){rating=v;stars.forEach((b,i)=>{b.textContent=i<rating?"★":"☆";b.setAttribute("aria-pressed",String(i+1===rating));});$("save-rating").disabled=false;}
stars.forEach(b=>b.addEventListener("click",()=>setRating(Number(b.dataset.rating))));
(async()=>{
  if(!rideId){$("feedback-status").textContent="No completed trip selected. Open History to rate a past trip.";$("save-rating").disabled=true;return;}
  try{
    const d=await api(`/api/ops/rides/${encodeURIComponent(rideId)}/receipt/`);
    const r=d.receipt||d;
    $("pickup").textContent=r.pickup||"—";$("destination").textContent=r.destination||"—";
    $("service").textContent=r.category||"—";
    $("payment").textContent=r.payment_status==="paid"?"Paid online":r.payment_status==="cash_recorded"?"Cash collected":r.method||"Not recorded";
    $("fare").textContent=money(r.fare_kobo??r.final_fare_kobo);
    $("date").textContent=r.created_at?new Date(r.created_at).toLocaleDateString("en-NG",{dateStyle:"medium"}):"—";
  }catch(e){$("feedback-status").textContent=e.message;}
})();
$("save-rating").addEventListener("click",async()=>{
  if(!rating||!rideId)return;
  try{await api(`/api/ops/rides/${encodeURIComponent(rideId)}/rate/`,{method:"POST",body:JSON.stringify({stars:rating,comment:$("feedback").value.trim().slice(0,500)})});
    $("feedback-status").textContent=`Thanks — your ${rating}-star rating was saved.`;$("save-rating").disabled=true;}
  catch(e){$("feedback-status").textContent=e.message;}
});
const hist=$("save-trip-history");
if(hist){hist.textContent="View trip history";hist.addEventListener("click",()=>{location.href="history.html";});}
