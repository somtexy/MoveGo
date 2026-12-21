(() => {
  'use strict';
  const passenger = document.getElementById('bidding-panel');
  const driver = document.getElementById('driver-bidding-panel');
  if (!passenger && !driver) return;
  const base = '/api/bidding/';
  const naira = k => '₦' + Math.round((k || 0) / 100).toLocaleString();
  let token;
  async function req(url, method = 'GET', data) {
    const opts = { credentials: 'same-origin', method, cache: 'no-store' };
    if (method === 'POST') {
      if (!token) {
        const r = await fetch('/api/auth/csrf/', { credentials: 'same-origin' });
        if (!r.ok) throw Error('Sign in again.');
        token = (await r.json()).csrfToken;
      }
      opts.headers = { 'X-CSRFToken': token, 'Content-Type': 'application/json' };
      opts.body = JSON.stringify(data || {});
    }
    const r = await fetch(url, opts), d = await r.json().catch(() => ({}));
    if (!r.ok) throw Error(d.error || 'Request failed.');
    return d;
  }
  const esc = s => String(s ?? '').replace(/[&<>"']/g, c =>
    ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));

  if (passenger) {
    const stateEl = passenger.querySelector('[data-state]');
    const input = passenger.querySelector('[data-offer]');
    const openBtn = passenger.querySelector('[data-open]');
    const cancelBtn = passenger.querySelector('[data-cancel]');
    const list = passenger.querySelector('[data-counters]');
    let rideId = null, suggested = null;
    async function load() {
      try {
        const active = await req('/api/ride-management/active/');
        rideId = active.ride?.id || null;
        if (!rideId) { stateEl.textContent = 'No active ride to bid on.'; openBtn.disabled = true; return; }
        const s = await req(`${base}rides/${rideId}/`);
        suggested = s.suggested_fare_kobo;
        if (s.bidding_status === 'closed') {
          stateEl.textContent = `Price agreed: ${naira(s.agreed_fare_kobo)}. Driver assigned.`;
          openBtn.disabled = cancelBtn.disabled = true; list.innerHTML = ''; return;
        }
        if (s.bidding_status === 'open') {
          stateEl.textContent = `Your offer ${naira(s.passenger_offer_kobo)} is live (suggested ${naira(suggested)}). Waiting for drivers…`;
          openBtn.disabled = true; cancelBtn.disabled = false;
          list.innerHTML = s.counters.length ? s.counters.map(c => `
            <div class="bid-counter">
              <div><strong>${esc(c.driver_name)}</strong> · ${c.rating ? '★ ' + c.rating : 'New driver'}<br>
              <small>${esc(c.car)} · ${esc(c.plate_number)} · ${c.eta_min} min away</small></div>
              <div><strong>${naira(c.amount_kobo)}</strong><br>
              <button type="button" data-choose="${c.bid_id}">Choose</button></div>
            </div>`).join('') : '<p>No driver counters yet.</p>';
          list.querySelectorAll('[data-choose]').forEach(b => b.addEventListener('click', async () => {
            b.disabled = true;
            try { await req(`${base}rides/${rideId}/choose/`, 'POST', { bid_id: Number(b.dataset.choose) }); }
            catch (e) { stateEl.textContent = e.message; }
            load();
          }));
          return;
        }
        stateEl.textContent = `Suggested fare ${naira(suggested)}. Name your price (minimum ${naira(s.floor_kobo)}).`;
        if (!input.value && suggested) input.value = Math.round(suggested / 100);
        openBtn.disabled = false; cancelBtn.disabled = true; list.innerHTML = '';
      } catch (e) { stateEl.textContent = e.message; }
    }
    openBtn.addEventListener('click', async () => {
      const offer = Math.round(Number(input.value) * 100);
      if (!offer) { stateEl.textContent = 'Enter your offer price.'; return; }
      openBtn.disabled = true;
      try { await req(`${base}rides/${rideId}/open/`, 'POST', { offer_kobo: offer }); }
      catch (e) { stateEl.textContent = e.message; }
      load();
    });
    cancelBtn.addEventListener('click', async () => {
      try { await req(`${base}rides/${rideId}/cancel/`, 'POST', {}); } catch (e) { stateEl.textContent = e.message; }
      load();
    });
    load(); setInterval(() => { if (!document.hidden) load(); }, 4000);
  }

  if (driver) {
    const stateEl = driver.querySelector('[data-state]');
    const list = driver.querySelector('[data-rides]');
    async function load() {
      try {
        const d = await req(base + 'driver/open/');
        if (!d.rides.length) { stateEl.textContent = 'No passenger offers near you right now.'; list.innerHTML = ''; return; }
        stateEl.textContent = 'Passenger offers near you — accept, counter, or pass.';
        list.innerHTML = d.rides.map(r => `
          <div class="bid-counter">
            <div><strong>${esc(r.pickup)} → ${esc(r.destination)}</strong><br>
            <small>${esc(r.category)} · ${r.eta_min} min to pickup · suggested ${naira(r.suggested_fare_kobo)}</small><br>
            Passenger offers <strong>${naira(r.passenger_offer_kobo)}</strong>
            ${r.my_counter_kobo ? `<br><small>Your counter: ${naira(r.my_counter_kobo)} (waiting)</small>` : ''}</div>
            <div class="bid-actions">
              <button type="button" data-accept="${r.ride_id}">Accept ${naira(r.passenger_offer_kobo)}</button>
              <span><input type="number" min="0" step="50" placeholder="Your price ₦" data-counter-input="${r.ride_id}">
              <button type="button" data-counter="${r.ride_id}">Counter</button></span>
              <button type="button" data-pass="${r.ride_id}">Pass</button>
            </div>
          </div>`).join('');
        const act = async (rideId, body) => {
          try {
            const x = await req(`${base}driver/rides/${rideId}/respond/`, 'POST', body);
            stateEl.textContent = x.state === 'assigned' ? `Ride accepted at ${naira(x.agreed_fare_kobo)}.` : 'Sent.';
          } catch (e) { stateEl.textContent = e.message; }
          load();
        };
        list.querySelectorAll('[data-accept]').forEach(b =>
          b.addEventListener('click', () => act(b.dataset.accept, { action: 'accept' })));
        list.querySelectorAll('[data-pass]').forEach(b =>
          b.addEventListener('click', () => act(b.dataset.pass, { action: 'decline' })));
        list.querySelectorAll('[data-counter]').forEach(b => b.addEventListener('click', () => {
          const input = list.querySelector(`[data-counter-input="${b.dataset.counter}"]`);
          const amount = Math.round(Number(input.value) * 100);
          if (!amount) { stateEl.textContent = 'Enter your counter price.'; return; }
          act(b.dataset.counter, { action: 'counter', amount_kobo: amount });
        }));
      } catch (e) { stateEl.textContent = e.message; }
    }
    load(); setInterval(() => { if (!document.hidden) load(); }, 4000);
  }
})();
