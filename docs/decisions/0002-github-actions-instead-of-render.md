# 0002: Scheduled jobs run on GitHub Actions until funded
**What:** The heartbeat (and later low-frequency ingest) runs as a GitHub Actions cron workflow, not Render.
**Why:** Render has no free tier for cron jobs or workers; the plan is $0 spend until Gate 1. Actions cron has a 5-minute floor and drifts, and a private repo gets limited free minutes, so the heartbeat runs every 30 minutes.
**What would change our mind:** M6 needs 1-2 minute trade polling, or Actions minutes run out. Then move jobs to a paid worker (Render, about $7/month) or an always-free VM.
