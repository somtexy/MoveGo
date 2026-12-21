(() => { "use strict";
/* SOS -> POST /api/ops/sos/; share -> POST /api/ops/rides/<id>/share/. Trusted contact stays on-device. */
const $=id=>document.getElementById(id);const KEY="movego_trusted_contact_v1";
try{document.documentElement.dataset.theme=localStorage.getItem("movego_app_theme")==="dark"?"dark":"light";}catch(_){document.documentElement.dataset.theme="light";}

async function csrf(){const r=await fetch("/api/auth/csrf/",{credentials:"same-origin"});if(!r.ok)throw new Error("Could not load security token.");return (await r.json()).csrfToken;}
async function api(path,options={}){const headers={Accept:"application/json"};if(options.body)headers["Content-Type"]="application/json";if((options.method||"GET")!=="GET")headers["X-CSRFToken"]=await csrf();const r=await fetch(path,{credentials:"same-origin",cache:"no-store",...options,headers});const data=await r.json().catch(()=>({}));if(!r.ok)throw new Error(data.error||`Request failed (${r.status})`);return data;}
const el=(tag,cls,txt)=>{const n=document.createElement(tag);if(cls)n.className=cls;if(txt!==undefined&&txt!==null)n.textContent=txt;return n;};
const money=k=>Number.isFinite(k)?new Intl.NumberFormat("en-NG",{style:"currency",currency:"NGN"}).format(k/100):"—";
const when=v=>v?new Date(v).toLocaleString("en-NG",{dateStyle:"medium",timeStyle:"short"}):"—";
const listOf=(d,...keys)=>{for(const k of keys)if(Array.isArray(d&&d[k]))return d[k];return Array.isArray(d)?d:[];};

function position(){return new Promise(resolve=>{if(!navigator.geolocation)return resolve(null);
 navigator.geolocation.getCurrentPosition(p=>resolve({latitude:p.coords.latitude,longitude:p.coords.longitude}),
  ()=>resolve(null),{timeout:6000,maximumAge:60000});});}
async function activeRide(){const data=await api("/api/trips/my/");return data.ride||null;}
const sosBtn=$("sos-button"),sosStatus=$("sos-status");
if(sosBtn)sosBtn.addEventListener("click",async()=>{
 if(!confirm("Send an SOS alert to MoveGo ops with your location (if available)? This does not contact emergency services — call them directly if you are in danger."))return;
 sosBtn.disabled=true;sosStatus.textContent="Sending SOS…";
 try{const [pos,ride]=await Promise.all([position(),activeRide().catch(()=>null)]);
  const payload={note:"SOS from Safety Center"};
  if(pos){payload.latitude=pos.latitude;payload.longitude=pos.longitude;}
  if(ride)payload.ride_id=ride.ride_id??ride.id;
  await api("/api/ops/sos/",{method:"POST",body:JSON.stringify(payload)});
  sosStatus.textContent="SOS sent to MoveGo ops. If you are in immediate danger, also contact emergency services directly.";}
 catch(e){sosStatus.textContent=`SOS failed: ${e.message}`;}finally{sosBtn.disabled=false;}});
const shareBtn=$("share-trip-button"),shareStatus=$("share-status");
if(shareBtn)shareBtn.addEventListener("click",async()=>{shareBtn.disabled=true;shareStatus.textContent="Creating share link…";
 try{const ride=await activeRide();if(!ride)throw new Error("You have no active trip to share right now.");
  const id=ride.ride_id??ride.id;
  const data=await api(`/api/ops/rides/${encodeURIComponent(id)}/share/`,{method:"POST",body:"{}"});
  const token=data.token||(data.share&&data.share.token);
  const url=data.share_url||data.url||(token?`${location.origin}/app/passenger/share.html?token=${encodeURIComponent(token)}`:null);
  if(!url)throw new Error("Share link was not returned.");
  shareStatus.replaceChildren();const link=el("a",null,url);link.href=url;
  shareStatus.append("Share this link with someone you trust: ",link);
  if(navigator.share){try{await navigator.share({title:"My MoveGo trip",url});}catch(_){}}
  else if(navigator.clipboard){try{await navigator.clipboard.writeText(url);shareStatus.append(" (copied)");}catch(_){}}}
 catch(e){shareStatus.textContent=e.message;}finally{shareBtn.disabled=false;}});
const status=$("contact-status");
function load(){try{const data=JSON.parse(localStorage.getItem(KEY)||localStorage.getItem("movego_demo_trusted_contact_v1")||"null");
 if(data&&typeof data.name==="string"&&typeof data.phone==="string"){$("contact-name").value=data.name;$("contact-phone").value=data.phone;
  status.textContent="A trusted contact is saved on this device only.";}}catch(_){}}
$("contact-form").addEventListener("submit",e=>{e.preventDefault();
 const name=$("contact-name").value.trim();const phone=$("contact-phone").value.replace(/[\s()-]/g,"").trim();
 if(!name||name.length>80||!/^\+?[0-9]{8,15}$/.test(phone)){status.textContent="Enter a name and valid phone number (8–15 digits).";return;}
 try{localStorage.setItem(KEY,JSON.stringify({name,phone}));
  status.textContent="Saved on this device only. MoveGo does not receive it and no message is sent automatically — use Share trip / SOS above.";}
 catch(_){status.textContent="Could not save on this device. Browser storage may be disabled.";}});
$("remove-contact").addEventListener("click",()=>{try{localStorage.removeItem(KEY);localStorage.removeItem("movego_demo_trusted_contact_v1");}catch(_){}
 $("contact-name").value="";$("contact-phone").value="";status.textContent="Locally saved contact cleared.";});
load();
})();
