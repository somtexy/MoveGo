# MoveGo maps + design upgrade (2026-12-20)
Extract over MoveGo repo (includes complete upgrade + bidding already in this tree).
No migration needed (frontend only). Push to GitHub -> Render auto-deploys.
Then hard-refresh / clear PWA cache on phone. Android app: re-sync frontend + rebuild APK.
Maps: Leaflet + CARTO light/dark OSM tiles (free, no key), OSM fallback, OSRM route line.
Geoapify backend routing/geocoding unchanged (keyed, server-side).
