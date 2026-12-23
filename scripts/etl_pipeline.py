"""
ETL pipeline - Bluestock Mutual Fund Analytics
==============================================
Extract   : reads the raw CSV files in data/raw/ (matched by name, e.g. "*nav_history*.csv")
Transform : cleans and validates each dataset
Load      : writes cleaned CSVs to data/processed/ and loads them into the SQLite
            star schema (sql/schema.sql) at data/db/bluestock_mf.db, then checks that
            the row counts in the database match the cleaned files.

Run from anywhere (no manual steps):
    python scripts/etl_pipeline.py
"""

from __future__ import annotations

import logging
import sqlite3
import sys
from pathlib import Path

import numpy as np
import pandas as pd
from sqlalchemy import create_engine, event, text
from sqlalchemy.exc import SQLAlchemyError

# ---------------------------------------------------------------------------
# Paths (built from this file's location, so nothing is hard-coded)
# ---------------------------------------------------------------------------
ROOT = Path(__file__).resolve().parent.parent
RAW_DIR = ROOT / "data" / "raw"
PROCESSED_DIR = ROOT / "data" / "processed"
DB_DIR = ROOT / "data" / "db"
DB_PATH = DB_DIR / "bluestock_mf.db"
SCHEMA_PATH = ROOT / "sql" / "schema.sql"
REPORTS_DIR = ROOT / "reports"

EXPENSE_RATIO_RANGE = (0.1, 2.5)          # valid expense ratio range, in %
VALID_TXN_TYPES = {"SIP", "Lumpsum", "Redemption"}
VALID_KYC = {"Verified", "Pending", "Rejected"}

logging.basicConfig(level=logging.INFO, format="%(asctime)s | %(levelname)-7s | %(message)s", datefmt="%H:%M:%S")
log = logging.getLogger("etl")


# ---------------------------------------------------------------------------
# Extract
# ---------------------------------------------------------------------------
def read_raw(keyword: str, required: bool = True) -> pd.DataFrame | None:
    """Read the raw CSV whose file name contains `keyword`."""
    matches = sorted(RAW_DIR.glob(f"*{keyword}*.csv"))
    if not matches:
        if required:
            raise FileNotFoundError(f"No raw file matching '*{keyword}*.csv' in {RAW_DIR}")
        log.warning("Optional file '*%s*.csv' not found - skipped", keyword)
        return None
    df = pd.read_csv(matches[0])
    log.info("Extracted %-28s %7d rows x %2d cols  (%s)", keyword, len(df), df.shape[1], matches[0].name)
    return df


def strip_text(df: pd.DataFrame) -> pd.DataFrame:
    """Trim stray spaces in every text column."""
    for col in df.select_dtypes(include=["object", "string"]).columns:
        df[col] = df[col].astype("string").str.strip()
    return df


def to_iso_date(series: pd.Series, name: str) -> pd.Series:
    """Parse dates to 'YYYY-MM-DD' text. ISO dates first; anything else is read as
    day-first (Indian style, e.g. 05/01/2024 = 5 Jan 2024). Unparseable dates are logged."""
    text_dates = series.astype("string").str.strip()
    parsed = pd.to_datetime(text_dates, errors="coerce", format="%Y-%m-%d")
    other = parsed.isna() & text_dates.notna()
    if other.any():
        parsed[other] = pd.to_datetime(text_dates[other], errors="coerce", format="mixed", dayfirst=True)
        log.info("%s: %d non-ISO dates converted (day-first)", name, int(other.sum()))
    bad = parsed.isna() & series.notna()
    if bad.any():
        log.warning("%s: %d unparseable dates set to NULL", name, int(bad.sum()))
    return parsed.dt.strftime("%Y-%m-%d")


# ---------------------------------------------------------------------------
# Transform
# ---------------------------------------------------------------------------
def clean_fund_master(df: pd.DataFrame) -> pd.DataFrame:
    df = strip_text(df.copy()).drop_duplicates(subset="amfi_code")
    df["launch_date"] = to_iso_date(df["launch_date"], "fund_master.launch_date")
    df = df.rename(columns={"min_sip_amount": "min_sip_amount_inr", "min_lumpsum_amount": "min_lumpsum_amount_inr"})
    return df


def clean_nav_history(df: pd.DataFrame) -> pd.DataFrame:
    """Parse dates, sort, remove duplicates, validate NAV > 0, forward-fill missing business days."""
    df = df.copy()
    df["date"] = pd.to_datetime(df["date"], errors="coerce")
    before = len(df)
    df = df.dropna(subset=["amfi_code", "date"])
    df = df.sort_values(["amfi_code", "date"]).drop_duplicates(subset=["amfi_code", "date"], keep="last")
    invalid = df["nav"].isna() | (df["nav"] <= 0)
    if invalid.any():
        log.warning("nav_history: %d rows with NAV <= 0 or missing set to NaN (will be forward-filled)", int(invalid.sum()))
        df.loc[invalid, "nav"] = np.nan
    log.info("nav_history: removed %d duplicate/undated rows", before - len(df))

    # Reindex every fund to the full business-day calendar, then forward-fill holidays/gaps.
    # (NAV is only published on business days, so weekends are not added.)
    frames = []
    for code, grp in df.groupby("amfi_code"):
        full_range = pd.bdate_range(grp["date"].min(), grp["date"].max(), name="date")
        g = grp.set_index("date").reindex(full_range)
        g["is_filled"] = g["nav"].isna().astype(int)
        g["nav"] = g["nav"].ffill()
        g["amfi_code"] = code
        frames.append(g.reset_index())
    out = pd.concat(frames, ignore_index=True)
    log.info("nav_history: %d NAV values forward-filled for missing business days", int(out["is_filled"].sum()))

    out["daily_return"] = out.groupby("amfi_code")["nav"].pct_change()
    out["date"] = out["date"].dt.strftime("%Y-%m-%d")
    return out[["amfi_code", "date", "nav", "daily_return", "is_filled"]]


def clean_transactions(df: pd.DataFrame) -> pd.DataFrame:
    """Standardise transaction types, validate amounts, fix dates, check KYC values."""
    df = strip_text(df.copy())
    type_map = {"sip": "SIP", "lumpsum": "Lumpsum", "lump sum": "Lumpsum", "lump-sum": "Lumpsum",
                "redemption": "Redemption", "redeem": "Redemption"}
    df["transaction_type"] = df["transaction_type"].str.lower().map(type_map).fillna(df["transaction_type"])
    bad_type = ~df["transaction_type"].isin(VALID_TXN_TYPES)
    df["kyc_status"] = df["kyc_status"].str.title()
    bad_kyc = ~df["kyc_status"].isin(VALID_KYC)
    df["date"] = to_iso_date(df["transaction_date"], "transactions.transaction_date")
    df["amount_inr"] = pd.to_numeric(df["amount_inr"], errors="coerce")
    bad_amount = df["amount_inr"].isna() | (df["amount_inr"] <= 0)

    drop = bad_type | bad_amount | df["date"].isna()
    log.info("transactions: invalid type=%d, amount<=0=%d, bad date=%d, unknown KYC=%d (KYC kept, flagged in log)",
             int(bad_type.sum()), int(bad_amount.sum()), int(df["date"].isna().sum()), int(bad_kyc.sum()))
    df = df[~drop].drop_duplicates()
    df = df.drop(columns=["transaction_date"]).reset_index(drop=True)
    df.insert(0, "transaction_id", range(1, len(df) + 1))
    cols = ["transaction_id", "investor_id", "date", "amfi_code", "transaction_type", "amount_inr", "state", "city",
            "city_tier", "age_group", "gender", "annual_income_lakh", "payment_mode", "kyc_status"]
    return df[cols]


def clean_scheme_performance(df: pd.DataFrame) -> pd.DataFrame:
    """Make sure return columns are numeric, check expense ratio range, flag anomalies."""
    df = strip_text(df.copy())
    numeric_cols = [c for c in df.columns if c.endswith("_pct") or c in
                    ("alpha", "beta", "sharpe_ratio", "sortino_ratio", "aum_crore", "morningstar_rating")]
    reasons = pd.Series("", index=df.index)
    for col in numeric_cols:
        converted = pd.to_numeric(df[col], errors="coerce")
        non_numeric = converted.isna() & df[col].notna()
        reasons[non_numeric] += f"{col} not numeric; "
        df[col] = converted
    return_cols = ["return_1yr_pct", "return_3yr_pct", "return_5yr_pct"]
    missing = df[return_cols].isna()
    for col in return_cols:
        reasons[missing[col]] += f"{col} missing; "
    lo, hi = EXPENSE_RATIO_RANGE
    out_of_range = ~df["expense_ratio_pct"].between(lo, hi)
    reasons[out_of_range] += f"expense_ratio outside {lo}-{hi}%; "
    extreme = (df[["return_1yr_pct", "return_3yr_pct", "return_5yr_pct"]].abs() > 100).any(axis=1)
    reasons[extreme] += "return above 100%; "
    reasons[df["max_drawdown_pct"] > 0] += "positive max drawdown; "
    df["anomaly_flag"] = (reasons != "").astype(int)
    df["anomaly_reason"] = reasons.str.rstrip("; ").replace("", None)
    log.info("scheme_performance: %d of %d schemes flagged as anomalies", int(df["anomaly_flag"].sum()), len(df))
    keep = ["amfi_code", "return_1yr_pct", "return_3yr_pct", "return_5yr_pct", "benchmark_3yr_pct", "alpha", "beta",
            "sharpe_ratio", "sortino_ratio", "std_dev_ann_pct", "max_drawdown_pct", "aum_crore", "expense_ratio_pct",
            "morningstar_rating", "risk_grade", "anomaly_flag", "anomaly_reason"]
    return df[keep]


def clean_aum(df: pd.DataFrame) -> pd.DataFrame:
    df = strip_text(df.copy())
    df["date"] = to_iso_date(df["date"], "aum.date")
    return df.dropna(subset=["date"]).drop_duplicates(subset=["date", "fund_house"])


def clean_holdings(df: pd.DataFrame) -> pd.DataFrame:
    df = strip_text(df.copy())
    df = df.rename(columns={"market_value_cr": "market_value_crore"})   # unit in full in the column name
    df["portfolio_date"] = to_iso_date(df["portfolio_date"], "holdings.portfolio_date")
    totals = df.groupby("amfi_code")["weight_pct"].sum()
    off = totals[(totals - 100).abs() > 1]
    if len(off):
        log.warning("holdings: %d funds whose weights do not add up to ~100%%", len(off))
    return df.drop_duplicates(subset=["amfi_code", "stock_symbol", "portfolio_date"])


def clean_benchmark(df: pd.DataFrame) -> pd.DataFrame:
    df = strip_text(df.copy())
    df["date"] = pd.to_datetime(df["date"], errors="coerce")
    df = df.dropna(subset=["date"]).sort_values(["index_name", "date"]).drop_duplicates(subset=["date", "index_name"])
    df["daily_return"] = df.groupby("index_name")["close_value"].pct_change()
    df["date"] = df["date"].dt.strftime("%Y-%m-%d")
    return df[["date", "index_name", "close_value", "daily_return"]]


def clean_monthly(df: pd.DataFrame, keys: list[str]) -> pd.DataFrame:
    df = strip_text(df.copy())
    df["month"] = pd.to_datetime(df["month"], format="%Y-%m", errors="coerce").dt.strftime("%Y-%m")
    df.insert(1, "month_start", df["month"] + "-01")
    return df.dropna(subset=["month"]).drop_duplicates(subset=keys)


def build_dim_date(all_dates: pd.Series) -> pd.DataFrame:
    """Calendar table covering every date used by any fact table (full years)."""
    dates = pd.to_datetime(all_dates.dropna().unique())
    rng = pd.date_range(f"{dates.min().year}-01-01", f"{dates.max().year}-12-31", freq="D")
    d = pd.DataFrame({"dt": rng})
    fy_end_year = d["dt"].dt.year + (d["dt"].dt.month >= 4).astype(int)
    return pd.DataFrame({
        "date": d["dt"].dt.strftime("%Y-%m-%d"),
        "date_key": d["dt"].dt.strftime("%Y%m%d").astype(int),
        "year": d["dt"].dt.year,
        "quarter": d["dt"].dt.quarter,
        "month": d["dt"].dt.month,
        "month_name": d["dt"].dt.strftime("%b"),
        "year_month": d["dt"].dt.strftime("%Y-%m"),
        "day": d["dt"].dt.day,
        "day_of_week": d["dt"].dt.strftime("%a"),
        "is_weekend": (d["dt"].dt.dayofweek >= 5).astype(int),
        "fiscal_year": "FY" + (fy_end_year % 100).astype(str).str.zfill(2),
    })


# ---------------------------------------------------------------------------
# Load
# ---------------------------------------------------------------------------
def create_schema(engine) -> None:
    sql = SCHEMA_PATH.read_text(encoding="utf-8")
    raw = engine.raw_connection()
    try:
        raw.executescript(sql)
        raw.commit()
    finally:
        raw.close()
    log.info("Schema created from %s", SCHEMA_PATH.relative_to(ROOT))


def main() -> int:
    PROCESSED_DIR.mkdir(parents=True, exist_ok=True)
    DB_DIR.mkdir(parents=True, exist_ok=True)

    try:
        # ---- Extract + Transform -------------------------------------------------
        cleaned: dict[str, tuple[str, pd.DataFrame]] = {}   # table -> (csv name, dataframe)
        fund_master = clean_fund_master(read_raw("fund_master"))
        cleaned["dim_fund"] = ("01_fund_master_clean.csv", fund_master)
        cleaned["fact_nav"] = ("02_nav_history_clean.csv", clean_nav_history(read_raw("nav_history")))
        cleaned["fact_aum"] = ("03_aum_by_fund_house_clean.csv", clean_aum(read_raw("aum_by_fund_house")))
        cleaned["fact_sip_inflows"] = ("04_monthly_sip_inflows_clean.csv",
                                       clean_monthly(read_raw("monthly_sip_inflows"), ["month"]))
        cleaned["fact_category_inflows"] = ("05_category_inflows_clean.csv",
                                            clean_monthly(read_raw("category_inflows"), ["month", "category"]))
        cleaned["fact_performance"] = ("07_scheme_performance_clean.csv",
                                       clean_scheme_performance(read_raw("scheme_performance")))
        cleaned["fact_transactions"] = ("08_investor_transactions_clean.csv",
                                        clean_transactions(read_raw("investor_transactions")))
        cleaned["fact_holdings"] = ("09_portfolio_holdings_clean.csv", clean_holdings(read_raw("portfolio_holdings")))
        cleaned["fact_benchmark"] = ("10_benchmark_indices_clean.csv", clean_benchmark(read_raw("benchmark_indices")))

        # Referential checks: every fund code used in a fact must exist in dim_fund
        known = set(fund_master["amfi_code"])
        for table in ("fact_nav", "fact_transactions", "fact_performance", "fact_holdings"):
            unknown = set(cleaned[table][1]["amfi_code"]) - known
            if unknown:
                raise ValueError(f"{table} has amfi_codes missing from fund_master: {sorted(unknown)[:10]}")

        all_dates = pd.concat([cleaned[t][1][c] for t, c in [("fact_nav", "date"), ("fact_transactions", "date"),
                               ("fact_aum", "date"), ("fact_benchmark", "date"), ("fact_holdings", "portfolio_date"),
                               ("fact_sip_inflows", "month_start"), ("fact_category_inflows", "month_start")]])
        dim_date = build_dim_date(all_dates)
        cleaned["dim_date"] = ("00_dim_date.csv", dim_date)

        # ---- Write cleaned CSVs ----------------------------------------------------
        for table, (csv_name, df) in cleaned.items():
            df.to_csv(PROCESSED_DIR / csv_name, index=False)
        log.info("Wrote %d cleaned CSVs to %s", len(cleaned), PROCESSED_DIR.relative_to(ROOT))

        # ---- Load into SQLite --------------------------------------------------------
        engine = create_engine(f"sqlite:///{DB_PATH.as_posix()}")

        @event.listens_for(engine, "connect")
        def _fk_on(dbapi_conn, _):
            dbapi_conn.execute("PRAGMA foreign_keys = ON")

        create_schema(engine)
        load_order = ["dim_fund", "dim_date", "fact_nav", "fact_transactions", "fact_performance", "fact_aum",
                      "fact_holdings", "fact_benchmark", "fact_sip_inflows", "fact_category_inflows"]
        with engine.begin() as conn:
            for table in load_order:
                cleaned[table][1].to_sql(table, conn, if_exists="append", index=False, chunksize=5000)

        # ---- Verify row counts -------------------------------------------------------
        rows = []
        with engine.connect() as conn:
            for table in load_order:
                db_count = conn.execute(text(f"SELECT COUNT(*) FROM {table}")).scalar()
                csv_count = len(cleaned[table][1])
                rows.append({"table": table, "cleaned_csv": cleaned[table][0], "csv_rows": csv_count,
                             "db_rows": db_count, "match": db_count == csv_count})
            fk_errors = conn.execute(text("PRAGMA foreign_key_check")).fetchall()
        check = pd.DataFrame(rows)
        REPORTS_DIR.mkdir(exist_ok=True)
        check.to_csv(REPORTS_DIR / "etl_row_counts.csv", index=False)
        print("\n" + check.to_string(index=False))

        if not check["match"].all():
            log.error("Row counts do not match for: %s", ", ".join(check.loc[~check["match"], "table"]))
            return 1
        if fk_errors:
            log.error("%d foreign key violations found", len(fk_errors))
            return 1
        log.info("SUCCESS: all %d tables loaded, row counts match, no foreign key errors -> %s",
                 len(load_order), DB_PATH.relative_to(ROOT))
        return 0

    except FileNotFoundError as e:
        log.error("Missing input file: %s", e)
    except (ValueError, KeyError) as e:
        log.error("Data problem: %s", e)
    except (sqlite3.DatabaseError, SQLAlchemyError, pd.errors.DatabaseError) as e:
        log.error("Database error: %s", str(e).splitlines()[0])
    except Exception as e:  # last-resort catch so the run always ends with a clear message
        log.exception("Unexpected error: %s", e)
    return 1


if __name__ == "__main__":
    sys.exit(main())
