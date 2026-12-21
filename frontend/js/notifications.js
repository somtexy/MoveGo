(() => { "use strict";
/* Real notifications: GET /api/ops/notifications/, POST .../read/. */
const $=id=>document.getElementById(id);let filter="all",records=[];

async function csrf(){const r=await fetch("/api/auth/csrf/",{credentials:"same-origin"});if(!r.ok)throw new Error("Could not load security token.");return (await r.json()).csrfToken;}
async function api(path,options={}){const headers={Accept:"application/json"};if(options.body)headers["Content-Type"]="application/json";if((options.method||"GET")!=="GET")headers["X-CSRFToken"]=await csrf();const r=await fetch(path,{credentials:"same-origin",cache:"no-store",...options,headers});const data=await r.json().catch(()=>({}));if(!r.ok)throw new Error(data.error||`Request failed (${r.status})`);return data;}
const el=(tag,cls,txt)=>{const n=document.createElement(tag);if(cls)n.className=cls;if(txt!==undefined&&txt!==null)n.textContent=txt;return n;};
const money=k=>Number.isFinite(k)?new Intl.NumberFormat("en-NG",{style:"currency",currency:"NGN"}).format(k/100):"—";
const when=v=>v?new Date(v).toLocaleString("en-NG",{dateStyle:"medium",timeStyle:"short"}):"—";
const listOf=(d,...keys)=>{for(const k of keys)if(Array.isArray(d&&d[k]))return d[k];return Array.isArray(d)?d:[];};

const isRead=n=>Boolean(n.read_at||n.read);
function bucket(n){const k=String(n.kind||n.type||"").toLowerCase();if(/pay|payout|wallet|fare/.test(k))return "payment";if(/ride|trip|driver|scheduled|sos|safety/.test(k))return "ride";return "account";}
function render(){const unread=records.filter(n=>!isRead(n)).length;
 $("counter").textContent=`${unread} unread · ${records.length} notification${records.length===1?"":"s"}`;$("mark-all").disabled=!unread;
 const view=records.filter(n=>filter==="all"||bucket(n)===filter);$("notifications").replaceChildren();
 if(!view.length){const e=el("div","empty");const icon=el("span","emoji","🔔");
  e.append(icon,el("strong",null,records.length?"No notifications in this category":"No notifications yet"),
   el("p",null,records.length?"Choose another filter.":"Trip, payment and account updates will appear here."));
  $("notifications").append(e);return;}
 for(const n of view){const card=el("article","notification"+(isRead(n)?"":" unread"));
  const icon=el("span","notif-icon",bucket(n)==="ride"?"🚗":bucket(n)==="payment"?"💳":"👤");
  const content=el("div","notif-content");
  content.append(el("h2",null,n.title||"Update"),el("p",null,n.body||""),el("small",null,when(n.created_at)));
  if(!isRead(n)){const mark=el("button",null,"Mark as read");mark.type="button";
   mark.addEventListener("click",async()=>{mark.disabled=true;
    try{await api("/api/ops/notifications/read/",{method:"POST",body:JSON.stringify({ids:[n.id],id:n.id})});
     n.read_at=new Date().toISOString();render();}
    catch(e){$("message").textContent=e.message;mark.disabled=false;}});content.append(mark);}
  card.append(icon,content);
  if(!isRead(n)){const dot=el("span","unread-dot");dot.setAttribute("aria-label","Unread");card.append(dot);}
  $("notifications").append(card);}}
document.querySelectorAll("[data-filter]").forEach(b=>b.addEventListener("click",()=>{filter=b.dataset.filter;
 document.querySelectorAll("[data-filter]").forEach(x=>{const a=x===b;x.classList.toggle("active",a);x.setAttribute("aria-pressed",String(a));});render();}));
$("mark-all").addEventListener("click",async()=>{const ids=records.filter(n=>!isRead(n)).map(n=>n.id);if(!ids.length)return;$("mark-all").disabled=true;
 try{await api("/api/ops/notifications/read/",{method:"POST",body:JSON.stringify({ids,all:true})});
  records.forEach(n=>{n.read_at=n.read_at||new Date().toISOString();});$("message").textContent="All notifications marked as read.";}
 catch(e){$("message").textContent=e.message;}render();});
(async()=>{$("counter").textContent="Loading…";
 try{const data=await api("/api/ops/notifications/");records=listOf(data,"notifications","results","items");}
 catch(e){$("message").textContent=e.message;}render();})();
})();
