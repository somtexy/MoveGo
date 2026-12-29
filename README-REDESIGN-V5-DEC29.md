# MoveGo redesign v5 — home dashboard alignment fix (29 Dec)

Extract over the repo root (`C:\movego`), replacing files. Then:
`git add .` → `git commit -m "MoveGo v5 home alignment fix"` → `git push origin main`
If rejected (fetch first): `git pull origin main --rebase`, then push again. Do not force push.

## What was wrong
The home bottom sheet was shifted right and clipped at the right edge.
Old design CSS set the sheet to `width:100%`, and a generic section rule
also gave it a 16px side margin — 100% + 16px pushed it past the screen.

## What changed
- Bottom sheet spans edge to edge with no margin; symmetric 16px padding
  centres the category row, "Where to & for how much?", price + Find driver,
  and suggested places (measured 16px left / 16px right at 390px, 360px, 320px).
- Verified-drivers banner aligned to the same 16px edges; locate button
  raised clear above it; menu/locate on the same 16px grid.
- Destination search panel also edge-to-edge (same section-margin pattern).
- All 30 pages swept for right-edge overflow: home was the only offender.
- Cache-bust bumped to `?v=5-29dec` on indrive/loading CSS+JS (30 pages).
- Icons, dark design, lime CTAs, loading animations unchanged from v4.
