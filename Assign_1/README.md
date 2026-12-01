# Sprint 1 · Data Analyst — Place Laurier Due Diligence for Marché Nordique Capital

**420-977-VA · AI Development Project · LEA.EU Data Science & AI · Vanier College**

Due-diligence exploratory data analysis of **Place Laurier**, a Québec online marketplace (1,200 sellers, 32,000 customers, 75,000 orders across 2024–2025), prepared for the Investment Committee of **Marché Nordique Capital (MNC)**.

---

## Deliverables

| Deliverable | Path | Description |
|---|---|---|
| **Executed EDA Notebook** | `notebooks/eda_place_laurier.ipynb` | Full data-quality audit (12 defect types), reconciled order-level fact table (`F`), EDA, all **20 committee questions** (statistical tests, effect sizes, 21 charts, board answers), findings scorecard, 10 ranked recommendations, 9-item data wishlist, and limitations. |
| **One-Page Executive Summary** | `docs/Executive_Summary_Place_Laurier.pdf` | Board-ready 1-page PDF (English narrative + French *Chiffres clés* table), with every figure traceable to `notebooks/eda_place_laurier.ipynb`. |
| **PostgreSQL EDA Queries** | `sql/eda_queries.sql` | 8 reusable SQL queries targeting schema `laurier_raw` on Neon PostgreSQL (audit checks, monthly GMV, regional spend, `BIENVENUE10` retention, delivery performance, Simpson's paradox, cancellation drivers, and BNPL eligibility). |
| **Cleaning Log** | `data/cleaning_log.csv` | Structured summary of all 12 data-quality defects, affected row counts, and remediation actions. |
| **Interactive Dashboard (Stretch)** | `app/dashboard.py` | Streamlit investment-committee dashboard featuring the 5 decisive charts, interactive regional/channel/fulfilment filters, Simpson's paradox toggle, and 12-defect audit view. |

---

## Repository Structure

```text
Assign_1/
├── README.md
├── requirements.txt
├── data/
│   ├── cleaning_log.csv
│   └── raw/                              # 7 raw CSV tables (identical to Neon laurier_raw)
├── docs/
│   └── Executive_Summary_Place_Laurier.pdf
├── notebooks/
│   └── eda_place_laurier.ipynb           # Fully executed notebook with outputs & charts
├── sql/
│   ├── eda_queries.sql                   # 8 PostgreSQL EDA queries
│   └── schema.sql                        # PostgreSQL schema reference
├── src/
│   └── data_access.py                    # load_tables() / sql() helper (Neon Postgres or CSV)
└── tests/
    └── test_data_quality.py              # Raw data sanity tests
```

---

## How to Reproduce from a Fresh Clone

```bash
# 1. Clone the repository and navigate into Assign_1
git clone https://github.com/vilsan/AI_Develop_Project.git
cd AI_Develop_Project/Assign_1

# 2. Create and activate a Python virtual environment
python -m venv .venv
# Windows (PowerShell):
.venv\Scripts\Activate.ps1
# macOS / Linux:
# source .venv/bin/activate

# 3. Install dependencies
pip install -r requirements.txt

# 4. (Optional) Connect to Neon PostgreSQL
# Create a .env file in Assign_1/ with:
#   DATABASE_URL="postgresql://<user>:<password>@<host>/<db>?sslmode=require"
# If DATABASE_URL is not set, src/data_access.py automatically loads the identical local CSVs from data/raw/.

# 5. Run data-quality sanity tests (optional: pip install pytest)
pytest -q tests/test_data_quality.py

# 6. Open or re-execute the notebook
jupyter notebook notebooks/eda_place_laurier.ipynb

# 7. Launch the interactive Streamlit dashboard (stretch goal)
streamlit run app/dashboard.py
```

---

## Law 25 — Personal Data Handling Statement

In accordance with Québec's **Act Respecting the Protection of Personal Information in the Private Sector (Law 25)**:
- **Personal data present in the dataset:** The `customers` table contains customer-level attributes (`customer_id`, `city`, `region`, `postal_fsa`, `language_pref`, `signup_date`).
- **How it was handled:** All analyses, statistical tests, tables, and charts in `notebooks/eda_place_laurier.ipynb` and `docs/Executive_Summary_Place_Laurier.pdf` are **strictly aggregated** at the regional, cohort, or segment level. No individual customer rows or customer-level profiles are printed, charted, or published in any deliverable.

---

## AI Assistance Disclosure

AI assistance was used via Google's Antigravity IDE. 
