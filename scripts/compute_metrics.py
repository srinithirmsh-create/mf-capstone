"""
Fund performance metrics - Bluestock Mutual Fund Analytics
==========================================================
Computes, for all 40 schemes, from the cleaned data in data/processed/:
  * daily returns           nav_t / nav_(t-1) - 1
  * CAGR 1yr / 3yr          (NAV_end / NAV_start) ^ (1/n) - 1, n = trading days / 252
  * Sharpe ratio            (Rp - Rf) / Std(Rp) * sqrt(252), Rf = 6.5% a year
  * Sortino ratio           same, but the denominator uses negative-return days only
  * Alpha & Beta            OLS of fund daily returns on Nifty 100 (scipy.stats.linregress), alpha = intercept * 252
  * Maximum drawdown        min(NAV / running max - 1), with peak, trough and recovery dates
  * Tracking error          std(fund_return - benchmark_return) * sqrt(252)
  * Fund scorecard (0-100)  30% 3yr return + 25% Sharpe + 20% Alpha + 15% expense ratio (inverse) + 10% max DD (inverse)

Run from anywhere (after scripts/etl_pipeline.py):
    python scripts/compute_metrics.py
Outputs: reports/fund_scorecard.csv, reports/alpha_beta.csv
"""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd
from scipy import stats

ROOT = Path(__file__).resolve().parent.parent
PROCESSED = ROOT / "data" / "processed"
REPORTS = ROOT / "reports"

TRADING_DAYS = 252
RISK_FREE = 0.065                       # 6.5% a year (RBI repo rate proxy)
RF_DAILY = RISK_FREE / TRADING_DAYS
MARKET_INDEX = "NIFTY100"               # benchmark for alpha / beta

# Benchmark index that best matches each sub-category (used for tracking error)
CATEGORY_BENCHMARK = {
    "Large Cap": "NIFTY100", "Index": "NIFTY50", "Index/ETF": "NIFTY50",
    "Mid Cap": "NIFTY_MIDCAP150", "Small Cap": "BSE_SMALLCAP",
    "Flexi Cap": "NIFTY500", "Large & Mid Cap": "NIFTY500", "Value": "NIFTY500", "ELSS": "NIFTY500",
    "Liquid": "CRISIL_LIQUID", "Gilt": "CRISIL_GILT", "Short Duration": "CRISIL_GILT",
}

SCORE_WEIGHTS = {"return_3yr": 0.30, "sharpe": 0.25, "alpha": 0.20, "expense": 0.15, "max_dd": 0.10}


# ---------------------------------------------------------------------------
# Loading
# ---------------------------------------------------------------------------
def load_data(processed: Path = PROCESSED):
    """Return (fund_master, nav, benchmark, scheme_performance) from the cleaned CSVs."""
    needed = {"fund": "01_fund_master_clean.csv", "nav": "02_nav_history_clean.csv",
              "bench": "10_benchmark_indices_clean.csv", "perf": "07_scheme_performance_clean.csv"}
    missing = [f for f in needed.values() if not (processed / f).exists()]
    if missing:
        raise SystemExit(f"Missing {missing} in {processed}. Run: python scripts/etl_pipeline.py")
    fund = pd.read_csv(processed / needed["fund"])
    nav = pd.read_csv(processed / needed["nav"], parse_dates=["date"])
    bench = pd.read_csv(processed / needed["bench"], parse_dates=["date"])
    perf = pd.read_csv(processed / needed["perf"])
    return fund, nav, bench, perf


def wide_returns(nav: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    """NAV and daily returns as wide tables: one column per amfi_code, one row per date."""
    nav_wide = nav.pivot(index="date", columns="amfi_code", values="nav").sort_index()
    ret_wide = nav_wide / nav_wide.shift(1) - 1          # daily_return = nav_t / nav_t-1 - 1
    return nav_wide, ret_wide


def benchmark_returns(bench: pd.DataFrame) -> pd.DataFrame:
    level = bench.pivot(index="date", columns="index_name", values="close_value").sort_index()
    return level / level.shift(1) - 1


# ---------------------------------------------------------------------------
# Metrics
# ---------------------------------------------------------------------------
def cagr(nav_wide: pd.DataFrame, years: int) -> pd.Series:
    """CAGR over the last `years` years, using 252 trading days per year (not calendar days)."""
    n_days = years * TRADING_DAYS
    out = {}
    for code in nav_wide.columns:
        s = nav_wide[code].dropna()
        if len(s) <= n_days:
            out[code] = np.nan                            # not enough history
            continue
        start, end = s.iloc[-(n_days + 1)], s.iloc[-1]
        out[code] = (end / start) ** (TRADING_DAYS / n_days) - 1
    return pd.Series(out)


def sharpe(ret_wide: pd.DataFrame) -> pd.Series:
    return (ret_wide.mean() - RF_DAILY) / ret_wide.std() * np.sqrt(TRADING_DAYS)


def sortino(ret_wide: pd.DataFrame) -> pd.Series:
    downside_std = ret_wide.where(ret_wide < 0).std()     # negative-return days only
    return (ret_wide.mean() - RF_DAILY) / downside_std * np.sqrt(TRADING_DAYS)


def alpha_beta(ret_wide: pd.DataFrame, market: pd.Series) -> pd.DataFrame:
    """OLS: fund return = intercept + beta * market return. Alpha annualised = intercept * 252."""
    rows = {}
    for code in ret_wide.columns:
        df = pd.concat([ret_wide[code], market], axis=1, keys=["fund", "mkt"]).dropna()
        res = stats.linregress(df["mkt"], df["fund"])
        rows[code] = {"beta": res.slope, "alpha_ann_pct": res.intercept * TRADING_DAYS * 100,
                      "r_squared": res.rvalue ** 2, "p_value_beta": res.pvalue, "observations": len(df)}
    return pd.DataFrame.from_dict(rows, orient="index")


def max_drawdown(nav_wide: pd.DataFrame) -> pd.DataFrame:
    """Worst peak-to-trough fall, its peak and trough dates, and when (if ever) it recovered."""
    rows = {}
    for code in nav_wide.columns:
        s = nav_wide[code].dropna()
        running_max = s.cummax()
        dd = s / running_max - 1
        trough = dd.idxmin()
        peak = s.loc[:trough].idxmax()
        after = s.loc[trough:]
        recovered = after[after >= s.loc[peak]]
        rows[code] = {"max_drawdown_pct": dd.min() * 100, "dd_peak_date": peak.date(),
                      "dd_trough_date": trough.date(),
                      "dd_recovery_date": recovered.index[0].date() if len(recovered) else None,
                      "dd_days_peak_to_trough": int((trough - peak).days)}
    return pd.DataFrame.from_dict(rows, orient="index")


def tracking_error(ret_wide: pd.DataFrame, bench_ret: pd.DataFrame, index_for: dict) -> pd.Series:
    """std(fund_return - benchmark_return) * sqrt(252), against the given index for each fund."""
    out = {}
    for code, index_name in index_for.items():
        diff = (ret_wide[code] - bench_ret[index_name]).dropna()
        out[code] = diff.std() * np.sqrt(TRADING_DAYS)
    return pd.Series(out)


def percentile_score(values: pd.Series, higher_is_better: bool = True) -> pd.Series:
    """Rank funds and scale to 0-100 (best fund = 100, worst = 0)."""
    r = values.rank(ascending=higher_is_better, method="average")
    return (r - 1) / (r.max() - 1) * 100


def build_tables(fund, nav, bench, perf):
    nav_wide, ret_wide = wide_returns(nav)
    bench_ret = benchmark_returns(bench)

    ab = alpha_beta(ret_wide, bench_ret[MARKET_INDEX])
    dd = max_drawdown(nav_wide)
    index_for = fund.set_index("amfi_code")["sub_category"].map(CATEGORY_BENCHMARK).to_dict()

    m = fund.set_index("amfi_code")[["scheme_name", "fund_house", "category", "sub_category", "plan",
                                     "risk_category", "expense_ratio_pct"]].copy()
    m["cagr_1yr_pct"] = cagr(nav_wide, 1) * 100
    m["cagr_3yr_pct"] = cagr(nav_wide, 3) * 100
    m["return_5yr_pct_reported"] = perf.set_index("amfi_code")["return_5yr_pct"]   # NAV history < 5 years
    m["ann_volatility_pct"] = ret_wide.std() * np.sqrt(TRADING_DAYS) * 100
    m["sharpe_ratio"] = sharpe(ret_wide)
    m["sortino_ratio"] = sortino(ret_wide)
    m = m.join(ab[["alpha_ann_pct", "beta", "r_squared"]]).join(dd)
    m["tracking_error_nifty100_pct"] = tracking_error(ret_wide, bench_ret, {c: MARKET_INDEX for c in m.index}) * 100
    m["category_benchmark"] = pd.Series(index_for)
    m["tracking_error_category_pct"] = tracking_error(ret_wide, bench_ret, index_for) * 100
    m["aum_crore"] = perf.set_index("amfi_code")["aum_crore"]

    # ---- Scorecard -------------------------------------------------------
    m["score_return_3yr"] = percentile_score(m["cagr_3yr_pct"], True)
    m["score_sharpe"] = percentile_score(m["sharpe_ratio"], True)
    m["score_alpha"] = percentile_score(m["alpha_ann_pct"], True)
    m["score_expense"] = percentile_score(m["expense_ratio_pct"], False)       # lower fee = better
    m["score_max_dd"] = percentile_score(m["max_drawdown_pct"], True)          # less negative = better
    m["fund_score"] = sum(w * m[f"score_{k}"] for k, w in SCORE_WEIGHTS.items())
    m["score_rank"] = m["fund_score"].rank(ascending=False, method="min").astype(int)
    m["sharpe_rank"] = m["sharpe_ratio"].rank(ascending=False, method="min").astype(int)
    m = m.sort_values("fund_score", ascending=False)

    alpha_beta_table = (fund.set_index("amfi_code")[["scheme_name", "category", "sub_category"]]
                        .join(ab).join(m[["tracking_error_nifty100_pct"]])
                        .assign(benchmark=MARKET_INDEX)
                        .sort_values("alpha_ann_pct", ascending=False))
    return m.round(4), alpha_beta_table.round(4), nav_wide, ret_wide, bench_ret


def main() -> int:
    fund, nav, bench, perf = load_data()
    scorecard, ab_table, *_ = build_tables(fund, nav, bench, perf)
    REPORTS.mkdir(exist_ok=True)
    scorecard.reset_index().to_csv(REPORTS / "fund_scorecard.csv", index=False)
    ab_table.reset_index().to_csv(REPORTS / "alpha_beta.csv", index=False)
    cols = ["scheme_name", "fund_score", "cagr_3yr_pct", "sharpe_ratio", "alpha_ann_pct", "expense_ratio_pct", "max_drawdown_pct"]
    print("Top 10 funds by composite score (0-100):")
    print(scorecard[cols].head(10).round(2).to_string())
    print(f"\nSaved {REPORTS / 'fund_scorecard.csv'} and {REPORTS / 'alpha_beta.csv'} ({len(scorecard)} funds)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
