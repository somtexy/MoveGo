(() => { "use strict";
/* Driver wallet: /api/ops/wallet/, bank/, payouts/. */
const $=id=>document.getElementById(id);

async function csrf(){const r=await fetch("/api/auth/csrf/",{credentials:"same-origin"});if(!r.ok)throw new Error("Could not load security token.");return (await r.json()).csrfToken;}
async function api(path,options={}){const headers={Accept:"application/json"};if(options.body)headers["Content-Type"]="application/json";if((options.method||"GET")!=="GET")headers["X-CSRFToken"]=await csrf();const r=await fetch(path,{credentials:"same-origin",cache:"no-store",...options,headers});const data=await r.json().catch(()=>({}));if(!r.ok)throw new Error(data.error||`Request failed (${r.status})`);return data;}
const el=(tag,cls,txt)=>{const n=document.createElement(tag);if(cls)n.className=cls;if(txt!==undefined&&txt!==null)n.textContent=txt;return n;};
const money=k=>Number.isFinite(k)?new Intl.NumberFormat("en-NG",{style:"currency",currency:"NGN"}).format(k/100):"—";
const when=v=>v?new Date(v).toLocaleString("en-NG",{dateStyle:"medium",timeStyle:"short"}):"—";
const listOf=(d,...keys)=>{for(const k of keys)if(Array.isArray(d&&d[k]))return d[k];return Array.isArray(d)?d:[];};

const KIND={trip_earning:"Trip earning",commission_debt:"Commission owed (cash trip)",payout:"Payout to bank",payout_reversal:"Payout reversed",cancellation_fee:"Cancellation fee share",adjustment:"Adjustment"};
function renderWallet(w){const bal=w.balance_kobo??0;const balEl=$("balance");
 balEl.textContent=money(bal);balEl.classList.toggle("debt",bal<0);
 $("balance-note").textContent=bal<0?`You owe MoveGo ${money(-bal)} in commission from cash trips. It is deducted from future earnings/payouts.`
  :bal>0?"Available to request as a payout to your bank.":"No balance yet — completed trips will appear here.";
 if(w.min_payout_kobo)$("min-payout").textContent=money(w.min_payout_kobo);
 const bank=w.bank||w;
 if(bank.bank_name)$("bank-name").value=bank.bank_name;
 if(bank.bank_account_number)$("bank-account-number").value=bank.bank_account_number;
 if(bank.bank_account_name)$("bank-account-name").value=bank.bank_account_name;
 const entries=listOf(w,"entries","ledger","ledger_entries");
 const list=$("ledger-list");
 if(!entries.length){list.replaceChildren(el("div","empty","No wallet activity yet."));}
 else list.replaceChildren(...entries.map(e=>{const row=el("div","row");
  const left=el("span",null,`${KIND[e.kind]||e.kind||"Entry"}${e.note?` — ${e.note}`:""} · ${when(e.created_at)}`);
  const amt=el("strong",e.amount_kobo<0?"debt":null,`${e.amount_kobo<0?"−":"+"}${money(Math.abs(e.amount_kobo))}`);
  row.append(left,amt);return row;}));}
function renderPayouts(items){const list=$("payouts-list");
 if(!items.length){list.replaceChildren(el("div","empty","No payout requests yet."));return;}
 list.replaceChildren(...items.map(p=>{const row=el("div","row");
  row.append(el("span",null,`${when(p.created_at)} · ${p.bank_name||""} ${p.bank_account_number||""}${p.review_note?` — ${p.review_note}`:""}`),
   el("strong",null,`${money(p.amount_kobo)} · ${p.status}`));return row;}));}
async function load(){try{const data=await api("/api/ops/wallet/");renderWallet(data.wallet||data);}
 catch(e){$("balance-note").textContent=e.message;$("ledger-list").replaceChildren(el("div","empty",e.message));}
 try{const data=await api("/api/ops/wallet/payouts/");renderPayouts(listOf(data,"payouts","results"));}
 catch(e){$("payouts-list").replaceChildren(el("div","empty",e.message));}}
$("bank-form").addEventListener("submit",async e=>{e.preventDefault();const msg=$("bank-message");
 const payload={bank_name:$("bank-name").value.trim(),bank_account_number:$("bank-account-number").value.replace(/\s/g,""),
  bank_account_name:$("bank-account-name").value.trim()};
 if(!payload.bank_name||!/^\d{10}$/.test(payload.bank_account_number)||!payload.bank_account_name){
  msg.textContent="Enter bank name, a 10-digit account number, and the account name.";return;}
 const btn=e.target.querySelector("[type=submit]");btn.disabled=true;
 try{await api("/api/ops/wallet/bank/",{method:"POST",body:JSON.stringify(payload)});
  msg.textContent="Bank details saved.";load();}
 catch(err){msg.textContent=err.message;}finally{btn.disabled=false;}});
$("payout-form").addEventListener("submit",async e=>{e.preventDefault();const msg=$("payout-message");
 const amount=Number($("payout-amount").value);
 if(!Number.isFinite(amount)||amount<=0){msg.textContent="Enter an amount in naira.";return;}
 const btn=e.target.querySelector("[type=submit]");btn.disabled=true;
 try{await api("/api/ops/wallet/payouts/",{method:"POST",body:JSON.stringify({amount_kobo:Math.round(amount*100)})});
  msg.textContent="Payout requested. MoveGo ops reviews requests before paying to your bank.";
  e.target.reset();load();}
 catch(err){msg.textContent=err.message;}finally{btn.disabled=false;}});
load();
})();
