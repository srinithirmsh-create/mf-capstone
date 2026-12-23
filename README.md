# Capstone Project I – Mutual Fund Analytics (Bluestock Fintech)

End-to-end analytics on Indian mutual fund data: ETL pipeline → SQLite star schema → analysis notebooks → Power BI dashboard.

## Folder structure
```
mf_capstone/
├── data/
│   ├── raw/          ← original Bluestock CSVs (not on GitHub – NDA)
│   ├── processed/    ← cleaned CSVs written by the ETL pipeline
│   └── db/           ← bluestock_mf.db (SQLite, rebuilt by the pipeline)
├── notebooks/
│   ├── 04_performance_analytics.ipynb
│   └── 05_advanced_analytics.ipynb
├── scripts/
│   ├── etl_pipeline.py     ← extract, clean, load into SQLite, verify row counts
│   ├── run_queries.py      ← runs the 10 queries in sql/queries.sql
│   ├── compute_metrics.py  ← CAGR, Sharpe, Sortino, alpha/beta, drawdown, fund scorecard
│   ├── data_ingestion.py   ← Day 1: profile raw files, validate AMFI codes
│   ├── live_nav_fetch.py   ← live NAV from mfapi.in
│   └── recommender.py      ← risk appetite → top 3 funds by Sharpe ratio
├── sql/
│   ├── schema.sql          ← star schema (dim_fund, dim_date, fact_nav, fact_transactions, ...)
│   └── queries.sql         ← 10 analytical queries
├── dashboard/              ← bluestock_mf.pbix
├── reports/                ← CSV reports, charts, final report
├── data_dictionary.md      ← every table and column explained
└── requirements.txt
```

## How to run (Windows, from the project folder)
```
python -m venv venv
venv\Scripts\activate
pip install -r requirements.txt

python scripts/etl_pipeline.py        # builds data/processed/*.csv and data/db/bluestock_mf.db
python scripts/run_queries.py         # runs the 10 SQL queries
python scripts/compute_metrics.py     # reports/fund_scorecard.csv + reports/alpha_beta.csv
python scripts/recommender.py High    # fund recommendations (Low / Moderate / High)
```
Put the Bluestock CSV files in `data/raw/` first. Files are matched by name (e.g. `*nav_history*.csv`), so the numeric prefixes don't matter.

## Database (star schema)
| Table | Description |
|---|---|
| `dim_fund` | 40 schemes – fund house, category, plan, expense ratio, risk grade |
| `dim_date` | calendar with year, quarter, month, Indian fiscal year |
| `fact_nav` | daily NAV + daily return (46,000 rows) |
| `fact_transactions` | investor SIP / lumpsum / redemption transactions (32,778 rows) |
| `fact_performance` | returns, Sharpe, beta, alpha, AUM per scheme |
| `fact_aum` | quarter-end AUM by fund house |
| `fact_holdings`, `fact_benchmark`, `fact_sip_inflows`, `fact_category_inflows` | supporting tables |

See `data_dictionary.md` for every column.

## Notes
- Units are in column names: `_inr`, `_crore`, `_lakh_crore`, `_pct`.
- The scheme codes in the provided datasets are consistent with each other. On the live mfapi.in API, codes 125497, 119551, 120503, 119092 and 120841 return different funds, so `live_nav_fetch.py` uses the current Large Cap codes (119018, 119598, 120586, 118632, 120465, 120152).
- Dataset 06 was not part of the downloaded files.
