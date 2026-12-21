(() => { "use strict";
/* Real support: GET/POST /api/ops/support/ (optional ?ride_id=). */
const $=id=>document.getElementById(id);
const params=new URLSearchParams(location.search);const rideId=params.get("ride_id")||params.get("ride");

async function csrf(){const r=await fetch("/api/auth/csrf/",{credentials:"same-origin"});if(!r.ok)throw new Error("Could not load security token.");return (await r.json()).csrfToken;}
async function api(path,options={}){const headers={Accept:"application/json"};if(options.body)headers["Content-Type"]="application/json";if((options.method||"GET")!=="GET")headers["X-CSRFToken"]=await csrf();const r=await fetch(path,{credentials:"same-origin",cache:"no-store",...options,headers});const data=await r.json().catch(()=>({}));if(!r.ok)throw new Error(data.error||`Request failed (${r.status})`);return data;}
const el=(tag,cls,txt)=>{const n=document.createElement(tag);if(cls)n.className=cls;if(txt!==undefined&&txt!==null)n.textContent=txt;return n;};
const money=k=>Number.isFinite(k)?new Intl.NumberFormat("en-NG",{style:"currency",currency:"NGN"}).format(k/100):"—";
const when=v=>v?new Date(v).toLocaleString("en-NG",{dateStyle:"medium",timeStyle:"short"}):"—";
const listOf=(d,...keys)=>{for(const k of keys)if(Array.isArray(d&&d[k]))return d[k];return Array.isArray(d)?d:[];};

function render(tickets){const list=$("requests-list");list.replaceChildren();
 if(!tickets.length){list.append(el("div","empty","No support requests yet."));return;}
 for(const t of tickets){const a=el("article");const top=el("div","request-top");
  top.append(el("h3",null,t.subject||"Support request"),el("span","pill",t.status||"open"));
  const meta=el("small",null,[t.category,t.ride_id?`Trip #${t.ride_id}`:null,t.created_at?when(t.created_at):null].filter(Boolean).join(" · "));
  a.append(top,meta,el("p",null,t.details||""));
  if(t.admin_reply){const reply=el("p");reply.append(el("strong",null,"MoveGo support: "),document.createTextNode(t.admin_reply));a.append(reply);}
  list.append(a);}}
async function load(){try{const data=await api("/api/ops/support/");render(listOf(data,"tickets","requests","results"));}
 catch(e){const list=$("requests-list");list.replaceChildren(el("div","empty",`Could not load your requests: ${e.message}`));}}
if(rideId&&/^\d+$/.test(rideId)){const note=el("p","muted",`This request will be linked to trip #${rideId}.`);$("support-form").prepend(note);}
$("details").addEventListener("input",()=>{$("char-count").textContent=`${$("details").value.length} / 1000 characters`;});
$("support-form").addEventListener("submit",async e=>{e.preventDefault();
 const category=$("category").value,subject=$("subject").value.trim(),details=$("details").value.trim(),message=$("form-message");
 if(!category||subject.length<4||details.length<10){message.textContent="Select a category, enter a subject (at least 4 characters), and details (at least 10 characters).";return;}
 const btn=e.target.querySelector("[type=submit]");btn.disabled=true;
 try{const payload={category,subject,details};if(rideId&&/^\d+$/.test(rideId))payload.ride_id=Number(rideId);
  await api("/api/ops/support/",{method:"POST",body:JSON.stringify(payload)});
  e.target.reset();$("char-count").textContent="0 / 1000 characters";
  message.textContent="Request sent to MoveGo support. Replies appear below and in Notifications.";await load();}
 catch(err){message.textContent=err.message;}finally{btn.disabled=false;}});
load();
})();
