# MoveGo final deploy — GitHub web upload from phone (laptop off)

This zip contains ONLY the 80 changed/new files (443 KB total) from:
bidding + complete upgrade (scheduled rides, driver money, ratings, chat, SOS,
admin console) + maps/design upgrade + CORS edits for the Android app.
Paths inside the zip match your repo exactly. CORS is already applied —
you do NOT edit settings.py or requirements.txt yourself.

## GitHub web upload limits
- Max 100 files per upload, 25 MB per file. This pack: 80 files, largest
  file ~24 KB — well inside limits, ONE upload batch is enough IF your
  browser preserves folders.
- WARNING (phone): Android Chrome's file picker usually flattens folders —
  files would land in the repo root with wrong paths and break the app.
  Use Option A or B below, not a flat multi-select.

## Option A — folder-by-folder on phone (reliable, ~10 small batches)
1. Download + extract this zip on your phone (Files app).
2. Open github.com/somtexy/MoveGo in Chrome, log in, switch Chrome to
   "Desktop site" if buttons are hidden.
3. For EACH folder below: navigate into that folder in the repo
   (create it first if missing: Add file → Create new file, type
   `foldername/.gitkeep`, commit), then Add file → Upload files →
   select only that folder's files from the extracted zip → Commit changes.
   Folders: repo root (4 README files), backend/apps/ops (plus its
   management/commands and migrations subfolders), backend/apps/rides
   (plus migrations), backend/config, backend (requirements.txt),
   frontend, frontend/css, frontend/driver, frontend/js,
   frontend/passenger.
   Same-name files are overwritten automatically — that is correct.
4. After the last batch, Render (connected to GitHub) auto-deploys.
   Watch dashboard.render.com until the service says Live.

## Option B — laptop later (fastest, one command set)
Extract zip over your MoveGo folder, then:
  git add . && git commit -m "MoveGo final upgrade" && git push

## After deploy (Render dashboard, phone browser works)
1. Service → Shell tab:
     cd backend && python manage.py migrate
2. Cron (for scheduled-ride reminders/activation), every minute:
     cd backend && python manage.py activate_scheduled_rides
   If cron needs a paid plan, skip for now — scheduled rides still save.
3. Open https://movego-7n7u.onrender.com — first load can take ~50s
   (free-tier cold start). Then install/open the Android APK v3 and log in.

## Notes
- Keep DJANGO_DEBUG=false and a real DJANGO_SECRET_KEY in Render Environment.
- Approve real tariffs in the admin console before charging customers.
- Payout bank transfers remain manual after admin approval.
