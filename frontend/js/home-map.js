/* MoveGo live map v2 — Leaflet (light, low-data) + CARTO/OSM tiles, free, no key.
   Primary: CARTO basemaps (OSM data, fast CDN, light+dark). Fallback: OSM standard.
   Route line: verified geometry if present, else OSRM public router; on failure
   endpoints only — never a fake straight "road" line. Real markers only. */
(() => {
  'use strict';
  const root = document.getElementById('live-map');
  const label = document.getElementById('map-status');
  if (!root) return;
  const reduceMotion = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  let started = false;
  function init() {
    if (started) return; started = true;
    if (typeof window.L === 'undefined') {
      if (label) label.textContent = 'Map unavailable · Check connection';
      return;
    }
    const L = window.L;
    const map = L.map(root, {
      zoomControl: false, scrollWheelZoom: true, preferCanvas: true,
      zoomSnap: 0.25, zoomDelta: 0.5, wheelPxPerZoomLevel: 90,
      fadeAnimation: !reduceMotion, zoomAnimation: !reduceMotion,
      inertia: true, worldCopyJump: true,
    }).setView([9.0765, 7.3986], 13); // Abuja centre, default camera only
    L.control.zoom({ position: 'topright' }).addTo(map);
    const ATTR = '&copy; <a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noopener">OpenStreetMap</a> &copy; <a href="https://carto.com/attributions" target="_blank" rel="noopener">CARTO</a>';
    const tiles = {
      light: 'https://{s}.basemaps.cartocdn.com/light_all/{z}/{x}/{y}{r}.png',
      dark: 'https://{s}.basemaps.cartocdn.com/dark_all/{z}/{x}/{y}{r}.png',
    };
    let tileLayer = null, fellBack = false;
    function setTiles() {
      const dark = document.documentElement.dataset.theme === 'dark';
      const next = L.tileLayer(fellBack
        ? 'https://tile.openstreetmap.org/{z}/{x}/{y}.png'
        : tiles[dark ? 'dark' : 'light'], {
        maxZoom: 19, subdomains: 'abcd', detectRetina: false,
        keepBuffer: 2, updateWhenIdle: true,
        referrerPolicy: 'strict-origin-when-cross-origin', attribution: ATTR,
      });
      next.on('tileerror', () => {
        if (!fellBack) { fellBack = true; setTiles(); }
        else if (label) label.textContent = 'Map tiles unavailable · Check connection';
      });
      if (tileLayer) map.removeLayer(tileLayer);
      tileLayer = next.addTo(map);
    }
    setTiles();
    new MutationObserver(setTiles).observe(document.documentElement,
      { attributes: true, attributeFilter: ['data-theme'] });
    const pin = (cls, glyph) => L.divIcon({ className: '', iconSize: [34, 34], iconAnchor: [17, 32],
      html: '<div class="mg-pin ' + cls + '" aria-hidden="true"><span>' + glyph + '</span></div>' });
    const userIcon = L.divIcon({ className: '', iconSize: [20, 20], iconAnchor: [10, 10],
      html: '<div class="movego-user-dot" aria-hidden="true"></div>' });
    const driverIcon = L.divIcon({ className: '', iconSize: [40, 40], iconAnchor: [20, 20],
      html: '<div class="mg-driver" aria-hidden="true"><svg viewBox="0 0 24 24"><path d="M5 16l1.5-5A2 2 0 0 1 8.4 9.5h7.2a2 2 0 0 1 1.9 1.5L19 16M5 16h14M5 16v3m14-3v3M7.5 13h.01M16.5 13h.01"/></svg></div>' });
    const markers = {};
    let routeLine = null, routeHalo = null;
    function place(key, point, icon, popup) {
      if (!point || !Number.isFinite(point[0]) || !Number.isFinite(point[1])) return null;
      if (markers[key]) markers[key].setLatLng(point);
      else markers[key] = L.marker(point, { icon, zIndexOffset: key === 'driver' ? 950 : 900 })
        .addTo(map).bindPopup(popup);
      return markers[key];
    }
    function drawRoute(coords) {
      if (!Array.isArray(coords) || coords.length < 2) return;
      if (routeLine) { map.removeLayer(routeLine); map.removeLayer(routeHalo); }
      routeHalo = L.polyline(coords, { color: '#ffffff', weight: 9, opacity: .85, lineJoin: 'round', lineCap: 'round' }).addTo(map);
      routeLine = L.polyline(coords, { color: '#0a8a5c', weight: 5, opacity: .95, lineJoin: 'round', lineCap: 'round' }).addTo(map);
      map.fitBounds(routeLine.getBounds().pad(0.18), { animate: !reduceMotion, maxZoom: 15 });
    }
    async function routeBetween(a, b) {
      try {
        const url = 'https://router.project-osrm.org/route/v1/driving/' + a[1] + ',' + a[0] + ';' + b[1] + ',' + b[0] + '?overview=full&geometries=geojson';
        const r = await fetch(url);
        if (!r.ok) return;
        const j = await r.json();
        const c = j.routes && j.routes[0] && j.routes[0].geometry.coordinates;
        if (c) drawRoute(c.map(([lon, lat]) => [lat, lon]));
      } catch (_) { /* endpoints only, honestly */ }
    }
    let driverAnim = null;
    function moveDriver(point) {
      const m = markers.driver;
      if (!m || reduceMotion) { place('driver', point, driverIcon, 'Your driver'); return; }
      const from = m.getLatLng(), t0 = performance.now(), dur = 1200;
      cancelAnimationFrame(driverAnim);
      const step = (t) => {
        const k = Math.min(1, (t - t0) / dur), e = 1 - Math.pow(1 - k, 3);
        m.setLatLng([from.lat + (point[0] - from.lat) * e, from.lng + (point[1] - from.lng) * e]);
        if (k < 1) driverAnim = requestAnimationFrame(step);
      };
      driverAnim = requestAnimationFrame(step);
    }
    window.MoveGoMap = {
      map,
      setPickup: (p) => place('pickup', p, pin('pickup', '●'), 'Pickup'),
      setDestination: (p) => place('dest', p, pin('dest', '◆'), 'Destination'),
      setDriver: moveDriver,
      drawRoute, routeBetween,
      fit: () => {
        const pts = Object.values(markers).map((m) => m.getLatLng());
        if (pts.length > 1) map.fitBounds(L.latLngBounds(pts).pad(0.25), { animate: !reduceMotion, maxZoom: 15 });
      },
    };
    function locate(event) {
      event.preventDefault(); event.stopImmediatePropagation();
      if (!navigator.geolocation) { if (label) label.textContent = 'GPS unsupported'; return; }
      if (label) label.textContent = 'Finding your location…';
      navigator.geolocation.getCurrentPosition(({ coords }) => {
        const point = [coords.latitude, coords.longitude];
        place('user', point, userIcon, 'Your approximate location');
        map.flyTo(point, 15, { animate: !reduceMotion, duration: 1.1 });
        if (label) label.textContent = 'YOUR LOCATION';
        const text = document.querySelector('.origin-small');
        if (text) text.textContent = 'Approximate GPS position';
        sessionStorage.setItem('movego_home_gps', JSON.stringify({ lat: point[0], lon: point[1], at: Date.now() }));
      }, (err) => {
        if (label) label.textContent = err.code === 1 ? 'GPS permission denied' : 'GPS unavailable · Select pickup manually';
      }, { enableHighAccuracy: true, timeout: 12000, maximumAge: 30000 });
    }
    for (const id of ['locate-btn', 'location-card'])
      document.getElementById(id)?.addEventListener('click', locate, true);
    try {
      const route = JSON.parse(sessionStorage.getItem('movego_verified_route') || 'null');
      const p = route?.pickup, d = route?.destination;
      if ([p?.lat, p?.lon, d?.lat, d?.lon].every((v) => typeof v === 'number' && Number.isFinite(v))) {
        const a = [p.lat, p.lon], b = [d.lat, d.lon];
        window.MoveGoMap.setPickup(a);
        window.MoveGoMap.setDestination(b);
        const geom = route.geometry || route.coordinates;
        if (Array.isArray(geom) && geom.length > 1) drawRoute(geom);
        else { map.fitBounds(L.latLngBounds(a, b).pad(0.3), { animate: false, maxZoom: 14 }); routeBetween(a, b); }
        if (label) label.textContent = 'YOUR ROUTE';
      }
    } catch (_) { /* no verified route */ }
    setTimeout(() => map.invalidateSize(), 400);
    document.addEventListener('visibilitychange', () => { if (!document.hidden) map.invalidateSize(); });
  }
  if ('IntersectionObserver' in window) {
    const io = new IntersectionObserver((es) => {
      if (es.some((e) => e.isIntersecting)) { io.disconnect(); init(); }
    }, { rootMargin: '200px' });
    io.observe(root);
    setTimeout(init, 2500);
  } else init();
})();
