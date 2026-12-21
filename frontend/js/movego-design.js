/* MoveGo design helpers: skeleton shimmer on loading placeholders.
   Purely visual; never alters data or flow. */
(() => {
  'use strict';
  const LOADING = /^(loading|checking|finding|please wait)/i;
  function sweep(root) {
    (root || document).querySelectorAll('p,span,div,h2,h3,li').forEach((el) => {
      if (el.children.length || el.dataset.mgSkel) return;
      const t = (el.textContent || '').trim();
      if (t.length < 60 && LOADING.test(t)) {
        el.dataset.mgSkel = '1';
        el.classList.add('mg-skeleton');
        const obs = new MutationObserver(() => {
          if (!LOADING.test((el.textContent || '').trim())) {
            el.classList.remove('mg-skeleton'); obs.disconnect();
          }
        });
        obs.observe(el, { childList: true, characterData: true, subtree: true });
        setTimeout(() => { el.classList.remove('mg-skeleton'); obs.disconnect(); }, 15000);
      }
    });
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', () => sweep());
  else sweep();
  new MutationObserver((muts) => {
    for (const m of muts) for (const n of m.addedNodes) if (n.nodeType === 1) sweep(n);
  }).observe(document.documentElement, { childList: true, subtree: true });
})();
