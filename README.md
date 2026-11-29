# ServerForge v5 cloud prototype
Deploy privately first. No public production security review has been performed.
1. Put these files in a GitHub repository (do not commit tokens).
2. Create a Python web service on Render from the repository. Build: `pip install -r requirements.txt`. Start: `gunicorn --workers 1 --threads 8 --bind 0.0.0.0:$PORT app:app`.
3. Set PUBLIC_ORIGIN to the exact assigned HTTPS origin (no path). Redeploy if necessary. Health check: /health.
4. Open the HTTPS URL directly, then Killfeed > Game Server. Use a Nitrado token with service permission.
Sessions are isolated by random secure cookies, expire after 30 minutes, and are lost on restart. Keep one worker and one instance. No persistent user accounts, OAuth, background logs or Discord integration yet. Before public launch add rate limiting at the edge, independent security review, privacy policy, dependency scanning, and test with real Nitrado services. Existing offline tools may have external image/data dependencies; browser regression testing remains necessary.


## v5.2 Nasdara
Nasdara is selectable in the editor after entering a verified square map width in meters. Upload a verified map image manually. No external reference, terrain data or live tracking is supplied. Billing is not implemented.

## v5.3
Game Server is now directly accessible from Home; Killfeed opens its Dashboard. Both share the same Nitrado connection panel.

## v5.4
Shared verified server context across tools, session restoration and expiry checks. Tools still generate local files; no remote file transfer, live logs, Discord, or billing implemented. Replace app.py and index.html together.

## v5.5
Read-only server directory browser in shared tool bars. Uses selected service and existing session. Nitrado file listing endpoint and response shape require live verification. No file download or write support.

## v5.9 Private Development Edition
Upload these five files to the existing repository. In Render Environment add OWNER_KEY, DEV1_KEY and DEV2_KEY with separate random secrets of at least 32 characters (Generate is suitable). Only OWNER_KEY is needed if testing alone. Keep PUBLIC_ORIGIN set to the exact HTTPS site origin. Save and deploy. Browser prompts for username owner, dev1 or dev2 and the corresponding key. All application routes require authentication; /health is public and contains no private data. No public registration, payment processing or account database integration. Existing Nitrado sessions remain temporary and in memory. All three identities have equal tool permissions; there is no owner-only administration interface yet. Revoke access by removing or replacing a key and redeploying. Browser Basic authentication may remain cached until the browser is closed; use a private window for testing. Never share keys or database URLs in screenshots. Rotate any previously exposed database credentials. Existing free database expires December 28, 2026 according to the dashboard screenshot; it is not required by this edition.

## v6.0 — background ADM foundation (private owner only)
Replace all files, including new adm_sync.py. Set Render environment ADM_TOKEN (private Nitrado service token), ADM_SERVICE_ID (numeric service ID), ADM_DIRECTORY (exact remote directory containing .ADM files). Keep existing OWNER_KEY and PUBLIC_ORIGIN. One worker only, no preload. Worker polls every 60 seconds while Render is running; free service sleep interrupts polling. Latest five lexically sorted ADM files are retained in RAM, replaced by filename rather than appended on every poll. Restart loses cached logs. Game Server shows status and a button to load logs into existing analyzer, plus optional automatic dashboard refresh. Only owner can read this configured server's logs. This is not multi-tenant. Nitrado list/download response shapes and signed URL host require live verification; only HTTPS nitrado.net subdomains are allowed, redirects refused. No Discord posting or new management sections yet. Existing analyzer is unchanged and does not guarantee event-level deduplication across rotated files. No credentials should be committed to GitHub.

## v6.1 management rebuild
Upload all eight files. Existing private login and ADM environment settings remain. New management pages store configuration per private username and manually entered service ID in SQLite (`SF_DB`, default serverforge.sqlite3). Use a persistent Render disk and set SF_DB to a path on it for redeploy persistence. These records do not change Nitrado or Discord. Scheduler is a task registry, not an executor. Map is an ADM coordinate grid, not terrain. Discord OAuth/bot, enforcement, purchases, airdrops and live server controls are not implemented. ADM sync remains as in v6.0 and needs live verification.
