# Limitations & Data Gaps — Mobilité Montréal (Sprint 2)

This document records what the current BIXI + Open-Meteo marts **cannot** answer, the known structural breaks in the source data, and the specific data improvements to request from BIXI Montréal and the City.

## 1. Structural Breaks & What the Marts Cannot Say

### A. Member vs. Casual Rider Split Disappears in 2022 (`is_member`)
- **What happened:** In `era_a` (2014–2020) and `era_b` (2021), BIXI published an `is_member` flag (`0` / `1`). Starting in `era_c` (2022+), BIXI dropped this column completely.
- **How the pipeline handles it:** `is_member` is explicitly set to `NULL` in silver and `member_share` is `NULL` (never `0`) in `gold.daily_rides`.
- **What we cannot answer:** Any post-2021 question comparing commuter/member behavior against tourist/casual usage, or tracking member retention across the 2022 break.

### B. Station Identifier Continuity Break Across 2022 (`code:` vs. `name:`)
- **What happened:** Pre-2022 files identify stations by numeric code (`start_station_code` in `era_a`, `emplacement_pk_start` in `era_b`) joined to a separate `Stations_<year>.csv` file. From 2022 onward (`era_c`), BIXI removed station IDs and station master files, embedding only free-text station names and coordinates on every ride row.
- **How the pipeline handles it:** Station keys are namespaced (`code:6184` before 2022, `name:metro mont-royal (...)` after 2022) with accent/case normalization (`norm_name`).
- **What we cannot answer:** Direct multi-year station-level time series spanning 2021 → 2022+ without an external spatial/name crosswalk table. A station renamed by BIXI in 2023+ also splits into two `name:` keys in `gold.station_day`.

### C. No Native Ride ID — Synthetic Hash Limitations
- **What happened:** BIXI open data does not include a unique `ride_id`.
- **How the pipeline handles it:** We compute a deterministic MD5 hash of `(start_ts, end_ts, start_station_key, end_station_key)` to deduplicate overlapping extracts and re-exports.
- **What we cannot answer / risk:** Two genuinely distinct riders who undock from the exact same station at the exact same second (or millisecond in `era_c`) and dock at the exact same destination at the exact same second will collide and be deduplicated as one ride. In `era_a`/`era_b` (minute-level or second-level timestamps), this collision rate is slightly higher than in `era_c` (millisecond precision).

### D. Undocked / Abandoned Bikes & Truncated Durations
- **What happened:** ~1–2% of rides have no end station (`end_station_key = NULL`), and BIXI open data excludes rides shorter than 60 seconds or longer than 7,200 seconds (2 hours).
- **What we cannot answer:** Total fleet utilization for long-duration rentals (>2 hours), theft/loss rates, or true trip completion time for undocked rides.

### E. Single-Point Weather Approximation
- **What happened:** Open-Meteo hourly weather is fetched for a single central Montréal coordinate (`45.5088, -73.5878`).
- **What we cannot answer:** Micro-climate variations across the island (e.g., localized rain showers in Hochelaga vs. Westmount, or wind chill differences near the St. Lawrence River).

### F. DST Fall-Back Ambiguity
- **What happened:** During the November Daylight Saving Time fall-back, `01:00–01:59` local time occurs twice.
- **How the pipeline handles it:** `era_a`/`era_b` local timestamps and Open-Meteo local timestamps use `tz_localize(..., ambiguous="NaT")`, dropping ambiguous fall-back timestamps (while `era_c` UTC epoch-milliseconds preserve exact instants).
- **What we cannot answer:** Exact ride counts during the 1-hour DST fall-back window in pre-2022 seasons.

### G. No Personal Data (Law 25 Compliance)
- **What happened:** Neither BIXI open data nor Open-Meteo contains user IDs, account numbers, payment info, or device IDs.
- **What we cannot answer:** Individual rider frequency, churn, round-trip user patterns, or demographic equity analysis.

---

## 2. Data to Request from BIXI Montréal / City of Montréal

To unlock the next phase of mobility analytics and Sprint 3 ML modeling, Studio Mobilité recommends requesting:
1. **Native `ride_id`** — eliminates synthetic hash collisions and makes cross-file deduplication exact.
2. **Persistent `station_id`** in 2022+ exports (plus a historical `code ↔ station_id` crosswalk) — restores multi-year station-level continuity.
3. **Bike type / `is_ebike` flag** — e-bikes have different speed, duration, and elevation profiles than classic bikes; critical for demand forecasting and fleet rebalancing.
4. **Restored `is_member` (or pass-type) flag** — enables commuter vs. casual segmentation without exposing any personal data.
5. **Station dock capacity & real-time/hourly availability snapshots (GBFS)** — distinguishes *low demand* from *empty/full station stockouts* (censored demand).

---

## 3. What We Would Monitor Next
- **Station-level missingness & outage alerts** (detecting multi-day gaps like the planted 3-day outage automatically via daily volume anomaly checks).
- **Schema evolution alerting** integrated with Slack/email via Render webhooks when `exit 1` occurs.
- **Weather API completeness** alerting if `hours_observed < 24` for any day in `gold.weather_daily`.
