# Deployment Evidence & Comparison — Path A (VM + cron) vs. Path B (Docker Cron Job on Render)

Per project instructions (`Conturi de utilizat.txt`), cloud deployment uses **Render** (`https://dashboard.render.com`) alongside **MongoDB Atlas** (`https://cloud.mongodb.com`) and **Neon PostgreSQL** (`https://console.neon.tech`).

## Scheduler Configurations

### Path A — Without Docker (Linux VM / Local Task Scheduler + `cron`)
```cron
# 1st of every month at 06:15 (Montréal time)
15 6 1 * * cd /home/$USER/sprint2 && .venv/bin/python -m src.run_pipeline --season $(date +\%Y) --month $(date -d "last month" +\%m) >> data/logs/cron.log 2>&1
```

### Path B — With Docker (Render Cron Job — `render.yaml`)
- **Runtime:** Docker (`Dockerfile`, Python 3.12-slim)
- **Schedule:** `15 6 1 * *` (1st of every month at 06:15)
- **Secrets:** `MONGODB_URI` and `DATABASE_URL` stored in Render Environment Groups / Secret Variables (`sync: false`), never in code or image.
- **Ephemeral disk strategy:** Bronze files are downloaded at runtime via `python -m src.download_bixi` and Open-Meteo API, then registered by SHA-256 in MongoDB Atlas.
- **Failure alerting:** Render marks any non-zero exit code (`exit 1` from `SchemaDriftError` or `QualityGateError`) as a failed cron run and sends email/Slack notifications.

## Comparison Table (from experience)

| Dimension | Path A (VM + cron, no Docker) | Path B (Containerized Cron Job — Render / Cloud Run Job) |
|---|---|---|
| **Steps done by hand** | Provision VM, SSH in, install Python/venv/git, clone repo, create `.venv`, `pip install`, write `.env`, configure `crontab -e`, set up log rotation. | Connect Git repo / `render.yaml`, set `MONGODB_URI` & `DATABASE_URL` secrets in UI, click Deploy. |
| **Time to redeploy after a code change** | 2–5 min manual SSH + `git pull` + `pip install` (unless CI/CD SSH script is built). | Automatic on `git push` (~1–2 min Docker build). |
| **What runs when nothing is scheduled (and what it costs)** | The VM runs 24/7 even though the job runs ~10 min/month (continuous compute billing). | Nothing runs between schedules; scales to zero (billed only for execution minutes / free tier). |
| **Where the secrets live** | Plaintext `.env` file on the VM filesystem (protected only by UNIX file permissions). | Managed secret store (Render Environment Secrets / GCP Secret Manager), injected at runtime, never in Git or Docker image. |
| **How you know a run failed** | Must inspect `data/logs/cron.log`, configure `MAILTO` / local MTA, or query MongoDB `pipeline_runs`. | Non-zero exit code (`exit 1`) automatically marks the run Failed in the Render/Cloud console and triggers built-in alerts. |
| **What breaks if Python or a library is upgraded on the host** | System Python upgrade or `apt upgrade` can break `.venv` or compiled C extensions (`pyarrow`, `psycopg`). | Nothing — the Docker image pins Python 3.12-slim and all dependencies from `requirements.txt`. |
