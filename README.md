# ServerForge v5 cloud prototype
Deploy privately first. No public production security review has been performed.
1. Put these files in a GitHub repository (do not commit tokens).
2. Create a Python web service on Render from the repository. Build: `pip install -r requirements.txt`. Start: `gunicorn --workers 1 --threads 8 --bind 0.0.0.0:$PORT app:app`.
3. Set PUBLIC_ORIGIN to the exact assigned HTTPS origin (no path). Redeploy if necessary. Health check: /health.
4. Open the HTTPS URL directly, then Killfeed > Game Server. Use a Nitrado token with service permission.
Sessions are isolated by random secure cookies, expire after 30 minutes, and are lost on restart. Keep one worker and one instance. No persistent user accounts, OAuth, background logs or Discord integration yet. Before public launch add rate limiting at the edge, independent security review, privacy policy, dependency scanning, and test with real Nitrado services. Existing offline tools may have external image/data dependencies; browser regression testing remains necessary.
