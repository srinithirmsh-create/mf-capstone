"""
Simple Fund Recommender
-----------------------
Input : the investor's risk appetite  (Low / Moderate / High)
Output: the top 3 funds by Sharpe ratio within the matching risk grades.

Sharpe ratio is computed from daily NAV returns in nav_history:
    Sharpe = (mean daily return - daily risk-free rate) / std of daily returns * sqrt(252)
Risk-free rate = 6.5% a year (roughly the Indian 91-day T-bill yield).

Run from the project folder:
    python scripts/recommender.py              -> asks you for a risk appetite
    python scripts/recommender.py High         -> recommends straight away
    python scripts/recommender.py all          -> prints the table for all three appetites
"""

import sys
from pathlib import Path

import numpy as np
import pandas as pd

RISK_FREE_ANNUAL = 0.065
TRADING_DAYS = 252

# Which risk grades (from fund_master.risk_category) suit each appetite
APPETITE_TO_GRADES = {
    "Low": ["Low"],
    "Moderate": ["Moderate", "Moderately High"],
    "High": ["High", "Very High"],
}


ROOT = Path(__file__).resolve().parent.parent      # project folder (scripts/ is one level down)


def find_raw_dir():
    """data/raw inside the project folder, wherever the script is run from."""
    raw = ROOT / "data" / "raw"
    if not raw.exists():
        raise SystemExit(f"Could not find {raw}")
    return raw


def load_csv(raw_dir, keyword):
    """Find a CSV by part of its name, e.g. 'fund_master'."""
    matches = sorted(raw_dir.glob(f"*{keyword}*.csv"))
    if not matches:
        raise SystemExit(f"No CSV containing '{keyword}' in {raw_dir}")
    return pd.read_csv(matches[0])


def fund_sharpe_table(raw_dir=None):
    """Return one row per fund with its annualised return, volatility and Sharpe ratio."""
    raw_dir = raw_dir or find_raw_dir()
    fund_master = load_csv(raw_dir, "fund_master")
    nav = load_csv(raw_dir, "nav_history")

    nav["date"] = pd.to_datetime(nav["date"])
    nav = nav.sort_values(["amfi_code", "date"])
    nav["daily_return"] = nav.groupby("amfi_code")["nav"].pct_change()

    rf_daily = RISK_FREE_ANNUAL / TRADING_DAYS
    stats = nav.dropna(subset=["daily_return"]).groupby("amfi_code")["daily_return"].agg(["mean", "std"])
    stats["ann_return_pct"] = stats["mean"] * TRADING_DAYS * 100
    stats["ann_volatility_pct"] = stats["std"] * np.sqrt(TRADING_DAYS) * 100
    stats["sharpe_ratio"] = (stats["mean"] - rf_daily) / stats["std"] * np.sqrt(TRADING_DAYS)

    cols = ["scheme_name", "fund_house", "sub_category", "plan", "risk_category", "expense_ratio_pct"]
    table = fund_master.set_index("amfi_code")[cols].join(stats[["ann_return_pct", "ann_volatility_pct", "sharpe_ratio"]])
    return table.reset_index()


def recommend(risk_appetite, table=None, top_n=3):
    """Top `top_n` funds by Sharpe ratio for a risk appetite (Low / Moderate / High)."""
    appetite = risk_appetite.strip().capitalize()
    if appetite not in APPETITE_TO_GRADES:
        raise ValueError(f"Risk appetite must be one of {list(APPETITE_TO_GRADES)}, got '{risk_appetite}'")
    table = fund_sharpe_table() if table is None else table
    matching = table[table["risk_category"].isin(APPETITE_TO_GRADES[appetite])]
    top = matching.sort_values("sharpe_ratio", ascending=False).head(top_n).copy()
    top.insert(0, "rank", range(1, len(top) + 1))
    top.insert(0, "risk_appetite", appetite)
    return top.round({"ann_return_pct": 2, "ann_volatility_pct": 2, "sharpe_ratio": 2})


def print_recommendation(risk_appetite, table=None):
    rec = recommend(risk_appetite, table)
    grades = ", ".join(APPETITE_TO_GRADES[rec["risk_appetite"].iloc[0]])
    print(f"\nTop 3 funds for a {rec['risk_appetite'].iloc[0]} risk appetite (risk grades: {grades})")
    print("-" * 100)
    show = rec[["rank", "scheme_name", "risk_category", "ann_return_pct", "ann_volatility_pct", "sharpe_ratio", "expense_ratio_pct"]]
    print(show.to_string(index=False))
    return rec


if __name__ == "__main__":
    table = fund_sharpe_table()
    choice = sys.argv[1] if len(sys.argv) > 1 else input("Enter risk appetite (Low / Moderate / High, or 'all'): ")
    if choice.strip().lower() == "all":
        for appetite in APPETITE_TO_GRADES:
            print_recommendation(appetite, table)
    else:
        print_recommendation(choice, table)
    print("\nNote: past performance does not guarantee future returns. This is a study exercise, not investment advice.")
