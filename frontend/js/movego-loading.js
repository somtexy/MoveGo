"use strict";
/* MoveGo v3 loading: splash, progress bar, page transitions, button spinners,
   skeleton placeholders, map loading overlay. No fake data — visuals only. */
(() => {
  const reduced = matchMedia("(prefers-reduced-motion: reduce)").matches;
  // Splash (only on entry screens, once per session per page load)
  const entry = /(index|welcome|phone)\.html$/.test(location.pathname) || location.pathname.endsWith("/");
  let seen = false; try { seen = sessionStorage.getItem("mg-splash-seen") === "1"; } catch (e) {}
  if (!entry || seen) { /* no splash on inner pages / repeat views */ }
  else {
  try { sessionStorage.setItem("mg-splash-seen", "1"); } catch (e) {}
  const splash = document.createElement("div");
  splash.id = "mg-splash"; splash.setAttribute("aria-hidden", "true");
  splash.innerHTML = '<div class="mg-logo">Move<b>Go</b></div><div class="mg-bar"><i></i></div><div class="mg-tag">Your ride, your price</div>';
  document.body.appendChild(splash);
  const hideSplash = () => splash.classList.add("done");
  if (document.readyState === "complete") setTimeout(hideSplash, reduced ? 0 : 350);
  else addEventListener("load", () => setTimeout(hideSplash, reduced ? 0 : 350));
  setTimeout(hideSplash, 900); // never trap the user behind splash
  }

  // Top progress bar + page transition on internal navigation
  const bar = document.createElement("div"); bar.id = "mg-progress"; document.body.appendChild(bar);
  document.body.classList.add("mg-enter");
  document.addEventListener("click", e => {
    const a = e.target.closest("a[href]");
    if (!a || a.target === "_blank") return;
    const href = a.getAttribute("href") || "";
    if (!/\.html($|[?#])/.test(href) || href.startsWith("http")) return;
    bar.classList.add("on"); bar.style.width = "72%";
    document.body.classList.add("mg-leave");
  }, true);

  // Button spinners: primary actions show busy state until navigation/response
  document.addEventListener("click", e => {
    const b = e.target.closest("button");
    if (!b || b.disabled || b.classList.contains("mg-busy")) return;
    if (!b.matches(".primary,#save,#find-driver,[type=submit],.lime,.cta")) return;
    b.classList.add("mg-busy"); b.setAttribute("aria-busy", "true");
    setTimeout(() => { b.classList.remove("mg-busy"); b.removeAttribute("aria-busy"); }, 6000);
  }, true);
  document.addEventListener("submit", e => {
    const b = e.target.querySelector("button[type=submit],button.primary");
    if (b) { b.classList.add("mg-busy"); setTimeout(() => b.classList.remove("mg-busy"), 8000); }
  }, true);

  // Skeletons: any list still showing plain "Loading…" gets shimmer cards
  document.querySelectorAll(".empty,#trip-list,#payouts-list,#notifications-list").forEach(el => {
    if (/loading/i.test(el.textContent || "")) {
      el.innerHTML = '<div class="mg-skel-card"><div class="mg-skeleton" style="width:55%"></div><div class="mg-skeleton" style="width:85%"></div><div class="mg-skeleton" style="width:40%"></div></div>'.repeat(3);
    }
  });

  // Map loading overlay until tiles paint (Leaflet container present)
  const mapEl = document.querySelector("#map,.leaflet-container,[data-map]");
  if (mapEl) {
    const host = mapEl.parentElement || mapEl;
    if (getComputedStyle(host).position === "static") host.style.position = "relative";
    const ov = document.createElement("div");
    ov.className = "mg-map-loading";
    ov.innerHTML = '<div class="mg-map-pin"></div><span>Loading map…</span>';
    host.appendChild(ov);
    const done = () => ov.classList.add("done");
    const check = setInterval(() => {
      if (host.querySelector(".leaflet-tile-loaded,img.leaflet-tile")) { done(); clearInterval(check); }
    }, 400);
    setTimeout(() => { done(); clearInterval(check); }, 6000);
  }
})();
