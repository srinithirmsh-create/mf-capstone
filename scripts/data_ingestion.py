"""
Day 1 - Data Ingestion
----------------------
1. Loads every CSV in data/raw/ and prints shape, dtypes and head().
2. Flags simple anomalies (missing values, duplicate rows, empty files).
3. Explores the fund master (unique fund houses, categories, sub-categories, risk grades).
4. Validates AMFI codes: every code in fund_master must exist in nav_history.
5. Writes a data quality summary to reports/data_quality_summary.txt

Run from the project folder:   python scripts/data_ingestion.py
"""

from pathlib import Path
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent      # project folder
RAW_DIR = ROOT / "data" / "raw"
REPORT_DIR = ROOT / "reports"
REPORT_DIR.mkdir(exist_ok=True)

summary_lines = []          # everything we want in the final report


def log(text=""):
    """Print to screen AND keep a copy for the report."""
    print(text)
    summary_lines.append(str(text))


def find_column(df, keywords):
    """Return the first column whose name contains any of the keywords (case-insensitive)."""
    for col in df.columns:
        name = col.lower().replace(" ", "_")
        if any(k in name for k in keywords):
            return col
    return None


# ---------------------------------------------------------------
# STEP 1: Load all CSV files
# ---------------------------------------------------------------
csv_files = sorted(RAW_DIR.glob("*.csv"))
if not csv_files:
    raise SystemExit(f"No CSV files found in {RAW_DIR.resolve()} - copy the 10 datasets there first.")

datasets = {}
log("=" * 70)
log(f"LOADING {len(csv_files)} CSV FILES FROM {RAW_DIR}")
log("=" * 70)

for path in csv_files:
    name = path.stem                      # file name without .csv
    try:
        df = pd.read_csv(path)
    except Exception as e:
        log(f"\n[ERROR] Could not read {path.name}: {e}")
        continue
    datasets[name] = df

    log(f"\n--- {path.name} ---")
    log(f"Shape: {df.shape[0]} rows x {df.shape[1]} columns")
    log("Data types:")
    log(df.dtypes.to_string())
    log("First 5 rows:")
    log(df.head().to_string())

    # ---- simple anomaly checks ----
    issues = []
    if df.empty:
        issues.append("file is empty")
    missing = df.isnull().sum()
    missing = missing[missing > 0]
    if not missing.empty:
        issues.append("missing values -> " + ", ".join(f"{c}: {n}" for c, n in missing.items()))
    dupes = df.duplicated().sum()
    if dupes:
        issues.append(f"{dupes} fully duplicated rows")
    for col in df.columns:
        if df[col].dtype == object and any(k in col.lower() for k in ["date"]):
            issues.append(f"'{col}' is stored as text - convert with pd.to_datetime later")
    log("Anomalies: " + ("; ".join(issues) if issues else "none found"))

# ---------------------------------------------------------------
# STEP 2: Explore the fund master
# ---------------------------------------------------------------
master_key = next((k for k in datasets if "master" in k.lower()), None)
nav_key = next((k for k in datasets if "nav" in k.lower() and "history" in k.lower()), None) \
          or next((k for k in datasets if "nav" in k.lower()), None)

log("\n" + "=" * 70)
log("FUND MASTER EXPLORATION")
log("=" * 70)

if master_key:
    fm = datasets[master_key]
    log(f"Using file: {master_key}.csv")
    checks = {
        "Fund houses": ["fund_house", "amc"],
        "Categories": ["category"],
        "Sub-categories": ["sub_category", "subcategory", "sub-category"],
        "Risk grades": ["risk"],
    }
    for label, keys in checks.items():
        # make sure "category" doesn't accidentally match "sub_category"
        if label == "Categories":
            col = next((c for c in fm.columns
                        if "category" in c.lower() and "sub" not in c.lower()), None)
        else:
            col = find_column(fm, keys)
        if col:
            values = fm[col].dropna().unique()
            log(f"\n{label} ({col}) - {len(values)} unique:")
            log(", ".join(map(str, sorted(values, key=str))))
        else:
            log(f"\n{label}: no matching column found")
else:
    log("No file with 'master' in its name found - rename the fund master file or edit master_key.")

# ---------------------------------------------------------------
# STEP 3: Validate AMFI codes (fund_master vs nav_history)
# ---------------------------------------------------------------
log("\n" + "=" * 70)
log("AMFI CODE VALIDATION")
log("=" * 70)

if master_key and nav_key:
    fm, nav = datasets[master_key], datasets[nav_key]
    code_keys = ["amfi", "scheme_code", "schemecode", "code"]
    fm_col, nav_col = find_column(fm, code_keys), find_column(nav, code_keys)

    if fm_col and nav_col:
        master_codes = set(fm[fm_col].dropna().astype(str).str.strip())
        nav_codes = set(nav[nav_col].dropna().astype(str).str.strip())
        missing_codes = master_codes - nav_codes
        extra_codes = nav_codes - master_codes

        log(f"Codes in fund master ({fm_col}): {len(master_codes)}")
        log(f"Codes in NAV history ({nav_col}): {len(nav_codes)}")
        log(f"Master codes missing from NAV history: {len(missing_codes)}")
        if missing_codes:
            log("  -> " + ", ".join(sorted(missing_codes)[:50]))
        log(f"NAV codes not in master (orphans): {len(extra_codes)}")
        if extra_codes:
            log("  -> " + ", ".join(sorted(extra_codes)[:50]))
        log("RESULT: PASS - every master code has NAV data" if not missing_codes
            else "RESULT: FAIL - some codes have no NAV data")
    else:
        log("Could not find an AMFI/scheme code column in one of the files.")
else:
    log(f"Need both a fund master and a NAV history file (found master={master_key}, nav={nav_key}).")

# ---------------------------------------------------------------
# STEP 4: Save the data quality summary
# ---------------------------------------------------------------
out = REPORT_DIR / "data_quality_summary.txt"
out.write_text("\n".join(summary_lines), encoding="utf-8")
print(f"\nData quality summary saved to {out}")
