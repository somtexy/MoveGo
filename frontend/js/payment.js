"use strict";
(() => {
  const el = id => document.getElementById(id);
  let draft = null;
  try { draft = JSON.parse(sessionStorage.getItem("movego_ride_option_draft") || "null"); } catch {}
  const valid = draft && typeof draft.pickup === "string" && typeof draft.destination === "string" && ["Ride","Comfort","One Click","Couriers"].includes(draft.option) && Number.isSafeInteger(draft.estimated_fare_kobo);
  const message = el("message"), save = el("save");
  if (valid) {
    el("pickup").textContent = draft.pickup;
    el("destination").textContent = draft.destination;
    el("service").textContent = draft.option;
    const fmt=v=>new Intl.NumberFormat("en-NG",{style:"currency",currency:"NGN",maximumFractionDigits:0}).format(v/100);
    const bd=document.getElementById("fare-breakdown");
    if(bd){const total=draft.estimated_fare_kobo;const commission=Math.round(total*0.15);
      bd.innerHTML='<div class="row"><span>Agreed / estimated fare</span><b>'+fmt(total)+'</b></div>'
      +'<div class="row"><span>Booking fee</span><b>₦0</b></div>'
      +'<div class="row"><span>Driver receives (after 15% MoveGo commission)</span><b>'+fmt(total-commission)+'</b></div>'
      +'<div class="row total"><span>You pay</span><span>'+fmt(total)+'</span></div>'
      +'<p style="color:#888;font-size:12px;margin:8px 0 0">Starter estimate — final fare is set/locked by the MoveGo server, never by this screen.</p>';}
    el("fare").textContent = new Intl.NumberFormat("en-NG",{style:"currency",currency:"NGN",maximumFractionDigits:0}).format(draft.estimated_fare_kobo/100) + " (starter estimate)";
  } else {
    message.textContent = "Select real locations and a calculated fare first.";
  }
  document.querySelectorAll('input[name="payment"]').forEach(input => {
    /* v3: cash + Paystack both selectable; Paystack charged server-side after trip */
    input.addEventListener("change", update);
  });
  function update() {
    const selected = document.querySelector('input[name="payment"]:checked');
    document.querySelectorAll(".method").forEach(c => c.classList.toggle("selected", !!c.querySelector("input:checked")));
    save.disabled = !valid || !selected;
    if (valid) message.textContent = selected && selected.value==="paystack" ? "Paystack selected. You will pay securely after the trip — no charge on this screen." : "Cash selected. Pay your driver after the trip.";
  }
  const cash = document.querySelector('input[name="payment"][value="cash"]');
  if (cash) cash.checked = true;
  update();
  save.addEventListener("click", () => {
    const sel=document.querySelector('input[name="payment"]:checked'); if (!valid || !sel) return;
    sessionStorage.setItem("movego_payment_method", sel.value);
    window.location.href = "confirm-ride.html";
  });
})();
