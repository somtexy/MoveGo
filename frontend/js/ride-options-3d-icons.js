"use strict";
/* MoveGo v9: vehicle icons are inline SVG (no pictures). Fare/selection logic stays in ride-options.js. */
(() => {
  const P = {
    "Ride": '<path d="M4 16v3M20 16v3M3 16h18M5 16l1.6-5.2A2 2 0 0 1 8.5 9.3h7a2 2 0 0 1 1.9 1.5L19 16M7.5 13.5h.01M16.5 13.5h.01"/>',
    "Comfort": '<path d="M4 16v3M20 16v3M3 16h18M5 16l1.6-5.2A2 2 0 0 1 8.5 9.3h7a2 2 0 0 1 1.9 1.5L19 16M7.5 13.5h.01M16.5 13.5h.01"/><path d="m18.5 3 .6 1.6L20.7 5l-1.6.5L18.5 7l-.6-1.5L16.3 5l1.6-.4z"/>',
    "One Click": '<path d="m13 2-9 12h7l-1 8 10-12h-7l1-8Z"/>',
    "Couriers": '<path d="m12 2 9 5-9 5-9-5 9-5ZM3 7v10l9 5 9-5V7M12 12v10"/>',
    "Keke": '<path d="M5 20v-6a7 7 0 0 1 14 0v6M3 20h18M7 20a2 2 0 1 0 4 0M14 20a2 2 0 1 0 4 0M12 7v6M8.5 13h7"/>'
  };
  const icon = (type) => '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">' + P[type] + '</svg>';
  let scheduled = false, updating = false;
  function update() {
    scheduled = false;
    const root = document.getElementById("options");
    if (!root || updating) return;
    updating = true;
    try {
      const buttons = Array.from(root.querySelectorAll("button.option[data-option]"));
      if (!buttons.length) return;
      for (const button of buttons) {
        const type = button.dataset.option;
        if (!Object.prototype.hasOwnProperty.call(P, type)) continue;
        const holder = button.querySelector(".vehicle");
        if (holder && !holder.querySelector("svg")) holder.innerHTML = icon(type);
        if (type === "One Click") {
          const heading = button.querySelector(".option-body strong");
          if (heading && heading.textContent !== "inHurry") heading.textContent = "inHurry";
        }
      }
      if (!root.querySelector(".movego-keke-option")) {
        const card = document.createElement("button");
        card.type = "button"; card.disabled = true;
        card.className = "option movego-keke-option";
        card.setAttribute("aria-disabled", "true");
        card.title = "Keke booking coming soon";
        const holder = document.createElement("span");
        holder.className = "vehicle"; holder.innerHTML = icon("Keke");
        const body = document.createElement("span");
        body.className = "option-body";
        const heading = document.createElement("strong"); heading.textContent = "Keke";
        const caption = document.createElement("span"); caption.textContent = "Coming soon";
        body.append(heading, caption);
        const price = document.createElement("span");
        price.className = "price"; price.textContent = "Unavailable";
        card.append(holder, body, price);
        const comfort = root.querySelector('button.option[data-option="Comfort"]');
        if (comfort) comfort.insertAdjacentElement("afterend", card); else root.appendChild(card);
      }
    } finally { updating = false; }
  }
  function schedule() { if (!scheduled) { scheduled = true; queueMicrotask(update); } }
  function initialize() {
    const root = document.getElementById("options");
    if (!root) return;
    new MutationObserver(schedule).observe(root, { childList: true, subtree: true });
    schedule();
  }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", initialize, { once: true });
  else initialize();
})();
