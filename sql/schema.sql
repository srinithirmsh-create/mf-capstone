-- =====================================================================
-- Bluestock Mutual Fund Analytics - SQLite star schema
-- Database file: data/db/bluestock_mf.db  (built by scripts/etl_pipeline.py)
--
-- Dimensions : dim_fund, dim_date
-- Facts      : fact_nav, fact_transactions, fact_performance, fact_aum
-- Supporting : fact_holdings, fact_benchmark, fact_sip_inflows, fact_category_inflows
--
-- Units are written into column names: _inr = rupees, _crore = Rs crore,
-- _lakh_crore = Rs lakh crore, _pct = percent.
-- Dates are stored as ISO text 'YYYY-MM-DD' and join to dim_date.date.
-- =====================================================================

PRAGMA foreign_keys = ON;

DROP TABLE IF EXISTS fact_category_inflows;
DROP TABLE IF EXISTS fact_sip_inflows;
DROP TABLE IF EXISTS fact_benchmark;
DROP TABLE IF EXISTS fact_holdings;
DROP TABLE IF EXISTS fact_aum;
DROP TABLE IF EXISTS fact_performance;
DROP TABLE IF EXISTS fact_transactions;
DROP TABLE IF EXISTS fact_nav;
DROP TABLE IF EXISTS dim_date;
DROP TABLE IF EXISTS dim_fund;

-- ---------------------------------------------------------------------
-- Dimensions
-- ---------------------------------------------------------------------
CREATE TABLE dim_fund (
    amfi_code            INTEGER PRIMARY KEY,      -- AMFI scheme code (unique per scheme + plan)
    fund_house           TEXT    NOT NULL,
    scheme_name          TEXT    NOT NULL,
    category             TEXT    NOT NULL,         -- Equity / Debt
    sub_category         TEXT,                     -- Large Cap, Mid Cap, Liquid, ...
    plan                 TEXT CHECK (plan IN ('Regular', 'Direct')),
    launch_date          TEXT,
    benchmark            TEXT,
    expense_ratio_pct    REAL CHECK (expense_ratio_pct BETWEEN 0 AND 3),
    exit_load_pct        REAL,
    min_sip_amount_inr   INTEGER,
    min_lumpsum_amount_inr INTEGER,
    fund_manager         TEXT,
    risk_category        TEXT,                     -- Low / Moderate / Moderately High / High / Very High
    sebi_category_code   TEXT
);

CREATE TABLE dim_date (
    date            TEXT    PRIMARY KEY,           -- 'YYYY-MM-DD'
    date_key        INTEGER NOT NULL UNIQUE,       -- YYYYMMDD
    year            INTEGER NOT NULL,
    quarter         INTEGER NOT NULL,
    month           INTEGER NOT NULL,
    month_name      TEXT    NOT NULL,
    year_month      TEXT    NOT NULL,              -- 'YYYY-MM'
    day             INTEGER NOT NULL,
    day_of_week     TEXT    NOT NULL,
    is_weekend      INTEGER NOT NULL,              -- 1 = Saturday/Sunday
    fiscal_year     TEXT    NOT NULL               -- Indian FY, e.g. 'FY25' = Apr 2024 - Mar 2025
);

-- ---------------------------------------------------------------------
-- Core facts
-- ---------------------------------------------------------------------
CREATE TABLE fact_nav (
    amfi_code       INTEGER NOT NULL REFERENCES dim_fund(amfi_code),
    date            TEXT    NOT NULL REFERENCES dim_date(date),
    nav             REAL    NOT NULL CHECK (nav > 0),
    daily_return    REAL,                          -- nav / previous nav - 1 (NULL on first day)
    is_filled       INTEGER NOT NULL DEFAULT 0,    -- 1 = NAV forward-filled for a missing business day
    PRIMARY KEY (amfi_code, date)
);

CREATE TABLE fact_transactions (
    transaction_id      INTEGER PRIMARY KEY,
    investor_id         TEXT    NOT NULL,
    date                TEXT    NOT NULL REFERENCES dim_date(date),
    amfi_code           INTEGER NOT NULL REFERENCES dim_fund(amfi_code),
    transaction_type    TEXT    NOT NULL CHECK (transaction_type IN ('SIP', 'Lumpsum', 'Redemption')),
    amount_inr          REAL    NOT NULL CHECK (amount_inr > 0),
    state               TEXT,
    city                TEXT,
    city_tier           TEXT,                      -- T30 = top 30 cities, B30 = beyond top 30
    age_group           TEXT,
    gender              TEXT,
    annual_income_lakh  REAL,
    payment_mode        TEXT,
    kyc_status          TEXT CHECK (kyc_status IN ('Verified', 'Pending', 'Rejected'))
);

CREATE TABLE fact_performance (
    amfi_code           INTEGER PRIMARY KEY REFERENCES dim_fund(amfi_code),
    return_1yr_pct      REAL,
    return_3yr_pct      REAL,
    return_5yr_pct      REAL,
    benchmark_3yr_pct   REAL,
    alpha               REAL,
    beta                REAL,
    sharpe_ratio        REAL,
    sortino_ratio       REAL,
    std_dev_ann_pct     REAL,
    max_drawdown_pct    REAL,
    aum_crore           REAL,
    expense_ratio_pct   REAL,
    morningstar_rating  INTEGER CHECK (morningstar_rating BETWEEN 1 AND 5),
    risk_grade          TEXT,
    anomaly_flag        INTEGER NOT NULL DEFAULT 0,  -- 1 = failed a validation rule
    anomaly_reason      TEXT
);

CREATE TABLE fact_aum (
    date            TEXT    NOT NULL REFERENCES dim_date(date),   -- quarter-end date
    fund_house      TEXT    NOT NULL,
    aum_lakh_crore  REAL    NOT NULL,
    aum_crore       REAL    NOT NULL,
    num_schemes     INTEGER,
    PRIMARY KEY (date, fund_house)
);

-- ---------------------------------------------------------------------
-- Supporting facts
-- ---------------------------------------------------------------------
CREATE TABLE fact_holdings (
    amfi_code           INTEGER NOT NULL REFERENCES dim_fund(amfi_code),
    stock_symbol        TEXT    NOT NULL,
    stock_name          TEXT,
    sector              TEXT,
    weight_pct          REAL CHECK (weight_pct BETWEEN 0 AND 100),
    market_value_crore  REAL,
    current_price_inr   REAL,
    portfolio_date      TEXT REFERENCES dim_date(date),
    PRIMARY KEY (amfi_code, stock_symbol, portfolio_date)
);

CREATE TABLE fact_benchmark (
    date            TEXT    NOT NULL REFERENCES dim_date(date),
    index_name      TEXT    NOT NULL,              -- NIFTY50, NIFTY100, BSE_SMALLCAP, ...
    close_value     REAL    NOT NULL,
    daily_return    REAL,
    PRIMARY KEY (date, index_name)
);

CREATE TABLE fact_sip_inflows (
    month                       TEXT PRIMARY KEY,  -- 'YYYY-MM'
    month_start                 TEXT REFERENCES dim_date(date),
    sip_inflow_crore            REAL,
    active_sip_accounts_crore   REAL,
    new_sip_accounts_lakh       REAL,
    sip_aum_lakh_crore          REAL,
    yoy_growth_pct              REAL               -- NULL for the first 12 months (no prior year)
);

CREATE TABLE fact_category_inflows (
    month               TEXT NOT NULL,             -- 'YYYY-MM'
    month_start         TEXT REFERENCES dim_date(date),
    category            TEXT NOT NULL,
    net_inflow_crore    REAL,
    PRIMARY KEY (month, category)
);

-- Indexes for the most common filters
CREATE INDEX idx_nav_date        ON fact_nav(date);
CREATE INDEX idx_txn_amfi        ON fact_transactions(amfi_code);
CREATE INDEX idx_txn_date        ON fact_transactions(date);
CREATE INDEX idx_txn_investor    ON fact_transactions(investor_id);
CREATE INDEX idx_benchmark_index ON fact_benchmark(index_name);
