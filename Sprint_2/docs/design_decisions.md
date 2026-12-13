# Architecture & Design Decisions — Mobilité Montréal (Sprint 2)

See [architecture.svg](architecture.svg) for the full end-to-end architecture diagram (`sources → bronze → silver → gold → consumers`, including MongoDB Atlas, Parquet, Neon PostgreSQL, Render scheduler, and operational monitoring).

## Five Key Design Decisions

### 1. Polyglot Persistence: MongoDB for Bronze Metadata/JSON, Parquet for Silver, PostgreSQL for Gold
- **Decision:** Store raw file manifests, Open-Meteo API JSON payloads, pipeline run logs, DQ results, and drift reports in **MongoDB Atlas**; store cleaned, uniform-schema ride records as partitioned **Parquet** files; and load aggregated analytical marts and typed operational tables into **Neon PostgreSQL**.
- **Rejected alternative:** Putting raw rides and raw weather JSON directly into PostgreSQL (or storing everything in MongoDB).
- **Why:**
  - Raw Open-Meteo responses and heterogeneous DQ/manifest documents are semi-structured JSON that evolve naturally in MongoDB without rigid DDL migrations.
  - Millions of raw ride rows would quickly exhaust the Neon PostgreSQL free tier (512 MB) and slow down analytical queries; columnar Parquet partitioned by `season=YYYY/month=MM` compresses ~10× better and is ideal for batch processing and ML feature extraction.
  - Analysts, BI dashboards, and SQL consumers need relational star-schema marts (`gold.daily_rides`, `gold.hourly_profile`, `gold.station_day`, `gold.weather_daily`) with primary keys, indexes, and SQL joins—where PostgreSQL excels.

### 2. Explicit Schema Registry & Fail-Fast on Unknown Headers (`SchemaDriftError`)
- **Decision:** Maintain an explicit registry of known BIXI header fingerprints (`era_a` 2014–2020, `era_b` 2021, `era_c` 2022+) with one dedicated adapter per era. If an incoming CSV header does not match any registered era, immediately raise `SchemaDriftError` and exit with code `1`.
- **Rejected alternative:** Best-effort fuzzy column matching (guessing column names) or silently skipping unrecognized files.
- **Why:** Silent skipping creates invisible data holes in monthly marts, while fuzzy guessing risks corrupting downstream metrics (e.g., mistaking UTC epoch-milliseconds for local timestamps or confusing station codes with station names). Stopping the run with exit code `1` surfaces the breaking change immediately to the scheduler and forces an engineer to inspect the new layout and register `era_d` intentionally.

### 3. Partitioned Delete-Insert Idempotency in Gold Loads
- **Decision:** Every gold mart load deletes existing rows for the target `season` (or `(season, month)`) and inserts the freshly recomputed aggregates inside a single transaction (`BEGIN ... DELETE ... INSERT ... COMMIT`).
- **Rejected alternative:** Append-only `INSERT` or row-by-row `UPSERT` (`ON CONFLICT DO UPDATE`).
- **Why:**
  - Append-only loads double ride counts whenever a month is re-run or backfilled.
  - Row-by-row upserts are slower for bulk mart refreshes and fail to remove stale keys if a station name normalization rule changes or a bad date is dropped during silver cleaning.
  - Delete-insert by partition is simple, fast, atomic, and guarantees that re-running any season or month produces byte-for-byte identical row counts and aggregates.

### 4. Hard Quality Gates (`pandera`) vs. Soft Warnings
- **Decision:** Enforce structural and domain invariants (non-null `ride_id`, tz-aware `America/Toronto` timestamps, duration within `[60, 7200]` seconds, coordinates within Montréal bounding box or `NULL`, valid `is_member` values) as **hard gates** using `pandera` that halt the pipeline (`exit 1`). Record statistical anomalies (duplicate share > 5%, missing end station share > 2%) as **soft warnings** in `dq_results` without stopping the run.
- **Rejected alternative:** Making every check a hard stop, or logging all errors as warnings and loading everything.
- **Why:** If a hard invariant is violated (e.g., naive timestamps shifted by 4–5 hours, or negative durations), downstream marts and ML models would be silently poisoned. Conversely, real-world operational events (e.g., 2.5% undocked bikes during a system outage or a re-exported overlapping CSV) are expected noise that should be cleaned, counted, and flagged for review rather than blocking monthly reporting.

### 5. Containerized Scheduled Batch Job (Render Cron Job with Docker) vs. Persistent VM + Cron
- **Decision:** Package the pipeline as a stateless Docker container (`Dockerfile`) and run it on a monthly schedule via a managed **Render Cron Job** (equivalent to GCP Cloud Run Job + Cloud Scheduler), injecting `MONGODB_URI` and `DATABASE_URL` via environment secrets rather than baking them into the image.
- **Rejected alternative:** Running the pipeline on a 24/7 Compute Engine / Linux VM with system `cron` and a manually maintained `.venv`.
- **Why:**
  - A monthly batch job runs for only ~1–15 minutes per month; a 24/7 VM wastes compute and money while idle.
  - Docker pins the exact Python and library versions (`pandas`, `pandera`, `pyarrow`, `psycopg`), eliminating host OS upgrade breakage.
  - Managed cron jobs capture stdout/stderr logs centrally, surface non-zero exit codes (`exit 1`) automatically, and keep secrets outside the codebase and container image.
  - Because container disks are ephemeral, bronze files are fetched at runtime (`src/download_bixi.py` / Open-Meteo API) or synced from object storage rather than baked into the image.
