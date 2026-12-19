# Sprint 2 · Data Engineer — Mobilité Montréal: BIXI + Weather Pipeline

**420-977-VA · AI Development Project · LEA.EU Data Science & AI · Vanier College**  
**Instructor:** Steve Ataky, Ph.D.

Studio Mobilité's monthly batch data pipeline for the City of Montréal's mobility data platform. It ingests **BIXI Montréal open trip data** (three incompatible historical formats: `2014–2020`, `2021`, `2022+`) and **Open-Meteo hourly weather data**, validates and normalizes them into a uniform silver Parquet layer, loads idempotent analytical marts into PostgreSQL (Neon), tracks manifests/logs/raw JSON in MongoDB Atlas, and computes season-over-season drift reports.

---

## Repository Structure

```
.
├── .github/workflows/mobilite_etl.yml # Free alternative: scheduled Docker cron on GitHub Actions
├── Dockerfile                         # Path B: stateless container for Render Cron Job / Cloud Run Job
├── render.yaml                        # Render Blueprint for scheduled Docker cron execution
├── requirements.txt                   # Pinned Python dependencies
├── pytest.ini                         # Pytest configuration (resolves src/)
├── .env.example                       # Environment variable template (never commit .env)
├── .gitignore                         # Excludes .env, .venv/, data/
├── sql/
│   └── schema.sql                     # Gold marts + ops tables DDL for Neon PostgreSQL
├── src/
│   ├── config.py                      # Paths, env vars, timezone (America/Toronto), silver schema
│   ├── storage.py                     # MongoDB Atlas (or JSONL fallback) + Neon Postgres (or SQLite fallback)
│   ├── schema_registry.py             # Era detection (era_a / era_b / era_c), adapters, SchemaDriftError
│   ├── bronze.py                      # SHA-256 file manifest, Open-Meteo fetch, weather_raw, run log
│   ├── silver.py                      # Cleaning rules with counts, pandera hard gates, soft warnings, parquet
│   ├── gold.py                        # Idempotent delete-insert marts + Mongo → Postgres ops tables
│   ├── drift.py                       # Schema drift, KPI continuity, PSI/KS distribution drift
│   ├── run_pipeline.py                # Single-command CLI orchestrator (exit 0 ok / exit 1 stopped)
│   └── download_bixi.py               # Discovers and downloads real BIXI season zips from bixi.com
├── tests/
│   └── test_pipeline.py               # Unit tests (era detection, SchemaDriftError, cleaning, PSI)
├── notebooks/
│   ├── 00_student_template.ipynb      # Starter template
│   └── pipeline_walkthrough.ipynb     # Executed walkthrough with evidence for every layer
└── docs/
    ├── architecture.svg               # End-to-end architecture diagram
    ├── design_decisions.md            # Five design decisions with rejected alternatives
    ├── LIMITATIONS.md                 # Known data gaps, structural breaks, and data requests
    ├── executive_summary.md           # One-page summary for the City's Mobility Director
    ├── deploy_guide.md                # GCP deployment reference
    └── deploy_evidence/               # Scheduler configs, ok/failed run logs, screenshots, comparison table
```

---

## Quick Start (From a Fresh Clone)

```bash
# 1. Clone and create virtual environment
git clone <repo-url>
cd "Sprint-2 - Data Engineering"
python -m venv .venv
# Windows PowerShell: .\.venv\Scripts\Activate.ps1
# macOS / Linux:      source .venv/bin/activate
pip install -r requirements.txt

# 2. Configure environment (optional: leave empty to run fully local with JSONL + SQLite)
cp .env.example .env
# Edit .env with your MONGODB_URI (MongoDB Atlas) and DATABASE_URL (Neon PostgreSQL)

# 3. Create PostgreSQL schemas once (when using Neon)
psql "$DATABASE_URL" -f sql/schema.sql

# 4. Run unit tests
pytest -q

# 5. Download real BIXI seasons spanning the 2022 format break (2021, 2023, 2024)
python -m src.download_bixi --seasons 2021 2023 2024

# 6. Run the pipeline per season and generate drift reports
python -m src.run_pipeline --season 2021
python -m src.run_pipeline --season 2023 --drift 2021 2023
python -m src.run_pipeline --season 2024 --drift 2023 2024
```

Without `.env` credentials, the pipeline automatically falls back to `data/bronze/_mongo_fallback/*.jsonl` and `data/gold.db` (SQLite) using the exact same code and table structures.

---

## Deployment (Render Docker Cron Job + GitHub Actions Alternative)

Per project configuration (`Conturi de utilizat.txt`), cloud scheduling runs on **Render** (`render.yaml` + `Dockerfile`, service: `mobilite-mtl-bixi-etl`) alongside **MongoDB Atlas** (`mobilite_bronze`) and **Neon PostgreSQL** (`mobilite-montreal`).

- **Live Render Docker Cron Job (`render.yaml`):** Runs on the `15 6 1 * *` schedule (1st of every month at 06:15 UTC) using our `Dockerfile`. Verified with both a green end-to-end run (**17.4s**: Open-Meteo → MongoDB Atlas `weather_raw` → `pandera` Silver validation → delete-insert into Neon `gold.weather_daily`) and a red failed run (`exit 1`) proving non-zero exit codes surface automatically in the UI.
- **Free Zero-Credit-Card Alternative (`.github/workflows/mobilite_etl.yml`):** GitHub Actions scheduled Docker workflow on the exact same `15 6 1 * *` cron schedule with manual `workflow_dispatch` supporting both `weather` (matches the Render 512 MB job) and `full` (BIXI + weather / `season=2099` gated failure testing).
- **Bronze files in ephemeral containers:** Because container disks are ephemeral, the Docker cron job fetches data at runtime (Open-Meteo API / `python -m src.download_bixi`) and registers every file by SHA-256 in MongoDB Atlas. *(Note: On Render's 512 MB RAM tier, the scheduled job runs the weather slice because the full 2.59 GB 2024 BIXI CSV exceeds 512 MB; full BIXI seasons are processed locally / in larger workers and stored in Atlas + Neon.)*
- **Secrets:** `MONGODB_URI` and `DATABASE_URL` are injected via Render Environment Secrets (`sync: false`) and GitHub Repository Secrets — never committed to Git or baked into the Docker image.
- **Comparison & Evidence:** See [`docs/deploy_evidence/comparison.md`](docs/deploy_evidence/comparison.md) for Path A (VM + cron) vs. Path B (Docker Cron Job) comparison, scheduler configs, screenshots, and run logs.

---

## Data Licences & Attribution

- **BIXI Montréal open trip data:** [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) via the Ville de Montréal open-data portal / `bixi.com/en/open-data/`.
- **Open-Meteo historical weather archive API:** [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) (`archive-api.open-meteo.com`).

---

## Québec Law 25 (Personal Data Statement)

**Neither BIXI Montréal open data nor Open-Meteo weather data contains any personal data** (no names, emails, account IDs, payment details, or device identifiers). The `is_member` column (pre-2022) is an anonymous binary flag (`0`/`1`), and `ride_id` is a synthetic MD5 hash of trip timestamps and station keys.

**What would change if rides carried a `user_id`:**
1. **Pseudonymization at bronze/silver boundary:** Hash `user_id` with a salted HMAC key stored in a secret manager before writing to silver Parquet; never expose raw `user_id` in gold marts.
2. **Access control & retention:** Enforce role-based access control (RBAC), encryption at rest, and a strict data retention/deletion policy (right to erasure under Law 25).
3. **Aggregation & k-anonymity:** Suppress or aggregate rare origin–destination–time cells in `gold.station_day` where fewer than $k$ distinct users appear, preventing re-identification of home/work commutes.
4. **Privacy Impact Assessment (PIA):** Document data flows, legal basis, and cross-border hosting (e.g., ensuring Canadian data residency where required).

---

## AI-Use Statement

As AI coding assistance I have used Google's Antigravity.

---

## Contribution Table

| Member | Responsibilities |
|---|---|
| Student / Team | Environment setup, MongoDB Atlas & Neon integration, real-data pipeline execution (2021, 2023, 2024), walkthrough notebook, Render & GitHub Actions deployment, architecture decisions, limitations & executive summary |
