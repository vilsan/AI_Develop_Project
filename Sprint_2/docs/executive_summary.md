# Executive Summary — Mobilité Montréal Data Platform

**To:** Director of Mobility, City of Montréal  
**From:** Studio Mobilité — Data Engineering Team  
**Date:** December 2026  
**Subject:** Monthly BIXI & Weather Data Pipeline — Capabilities, Monitoring, and Data Requests

---

## 1. What the Platform Delivers Every Month
Studio Mobilité has delivered an automated, scheduled data pipeline that ingests **BIXI Montréal open trip data** (CC BY 4.0) and **Open-Meteo hourly weather data** (CC BY 4.0) and publishes four clean, analysis-ready marts in PostgreSQL (Neon):

| Mart Table | Granularity | Business Value |
|---|---|---|
| `gold.daily_rides` | 1 row / day | Daily ride volume, mean/median trip duration, member share (pre-2022), joined with daily temperature and precipitation. |
| `gold.hourly_profile` | 1 row / season × hour | Commute-peak vs. midday demand curves across seasons for fleet scheduling. |
| `gold.station_day` | 1 row / station × day | Daily departures and arrivals per station to identify high-pressure hubs and rebalancing priorities. |
| `gold.weather_daily` | 1 row / day | Daily Montréal weather summary (`temp_mean_c`, `precip_mm`, `snow_cm`, `wind_max_kmh`, `rainy_day`, `hours_observed`). |

Every monthly run is **idempotent**: re-running or backfilling any month produces identical numbers without duplicating rides. All raw files are hashed (SHA-256) and catalogued in MongoDB Atlas for full auditability.

---

## 2. What the Platform Watches Automatically
Rather than silently loading broken data, the platform monitors itself on every run and halts (`exit 1`) with an alert when critical invariants fail:
- **Schema Drift Protection:** Automatically detects all three historical BIXI file formats (`2014–2020`, `2021`, `2022+`). If BIXI changes its CSV columns overnight, the pipeline stops immediately (`SchemaDriftError`) instead of corrupting downstream tables.
- **Data Quality Gates & Cleaning Log:** Automatically repairs swapped latitude/longitude coordinates, nulls out-of-bounds `(0, 0)` coordinates, drops impossible timestamps (`end < start`) and out-of-range durations (`< 1 min` or `> 2 h`), deduplicates overlapping monthly extracts, and records exact repair counts in `ops.dq_results`.
- **Season-over-Season Drift Monitoring:** Automatically computes **KPI continuity** (e.g., flagging the disappearance of `is_member` in 2022) and **distribution drift** (PSI and KS tests on trip duration, hour-of-day, and weekday mix) in `ops.drift_report`, distinguishing engineering breaks from real rider behavior shifts.

---

## 3. What the Platform Cannot Yet Answer & Data to Request from BIXI
Our marts are strictly honest about source limitations (documented in `docs/LIMITATIONS.md`). Because neither BIXI nor Open-Meteo contains personal data, the platform is fully compliant with **Québec Law 25**, but cannot track individual riders. Additionally, BIXI's 2022 format change removed key fields.

To unlock fleet rebalancing, e-bike planning, and next-month ML demand forecasting, we recommend requesting five additions from BIXI Montréal:
1. **Native `ride_id`:** Replaces synthetic hashing and guarantees exact deduplication.
2. **Persistent `station_id` (post-2021):** Restores seamless multi-year tracking of individual stations across the 2022 format break.
3. **Bike type (`classic` vs. `e-bike`):** Essential for understanding changing trip durations, hill-climb demand, and battery-charging logistics.
4. **Restored `is_member` / pass-type flag:** Re-enables commuter vs. casual/tourist segmentation without compromising privacy.
5. **Station dock capacity & stockout logs (GBFS):** Distinguishes genuinely low demand from empty or full docks.
