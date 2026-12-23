"""
Day 1 - Live NAV fetch from mfapi.in
------------------------------------
Calls https://api.mfapi.in/mf/<scheme_code> for each scheme,
turns the JSON into a table and saves one raw CSV per scheme
plus one combined file in data/raw/.

Run from the project folder:   python scripts/live_nav_fetch.py
"""

from pathlib import Path
import time
import requests
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent      # project folder
RAW_DIR = ROOT / "data" / "raw"
RAW_DIR.mkdir(parents=True, exist_ok=True)

# NOTE: the codes given in the task (125497, 119551, 120503, 119092, 120841) return
# DIFFERENT funds on mfapi.in (e.g. 125497 = SBI Small Cap). Only 118632 was correct.
# "Bluechip" / "Top 100" funds were renamed "Large Cap", so the correct
# Direct-Growth codes, checked on mfapi.in, are used below.
SCHEMES = {
    119018: "HDFC Large Cap (was HDFC Top 100)",
    119598: "SBI Large Cap (was SBI Bluechip)",
    120586: "ICICI Pru Large Cap (was ICICI Bluechip)",
    118632: "Nippon India Large Cap",
    120465: "Axis Large Cap (was Axis Bluechip)",
    120152: "Kotak Large Cap (was Kotak Bluechip)",
}


def fetch_nav(scheme_code):
    """Download NAV history for one scheme and return it as a DataFrame."""
    url = f"https://api.mfapi.in/mf/{scheme_code}"
    response = requests.get(url, timeout=30)
    response.raise_for_status()                # stop if the server returned an error
    payload = response.json()                  # {"meta": {...}, "data": [{"date":..,"nav":..}], "status": ..}

    meta = payload.get("meta", {})
    df = pd.DataFrame(payload.get("data", []))
    if df.empty:
        return df, meta

    # clean types: date text -> real date, nav text -> number
    df["date"] = pd.to_datetime(df["date"], format="%d-%m-%Y")
    df["nav"] = pd.to_numeric(df["nav"], errors="coerce")

    # add the scheme info to every row
    df["scheme_code"] = scheme_code
    df["scheme_name"] = meta.get("scheme_name")
    df["fund_house"] = meta.get("fund_house")
    df["scheme_category"] = meta.get("scheme_category")
    return df.sort_values("date"), meta


all_frames = []
for code, short_name in SCHEMES.items():
    try:
        df, meta = fetch_nav(code)
    except Exception as e:
        print(f"[ERROR] {code} ({short_name}): {e}")
        continue

    if df.empty:
        print(f"[WARN] {code} ({short_name}): no NAV data returned")
        continue

    # sanity check: does the fund house we got match what we expected?
    expected_amc = short_name.split()[0].lower()
    if expected_amc not in str(meta.get("fund_house", "")).lower():
        print(f"[CHECK] {code}: expected {short_name} but got '{meta.get('scheme_name')}'")

    out = RAW_DIR / f"live_nav_{code}.csv"
    df.to_csv(out, index=False)
    all_frames.append(df)
    print(f"[OK] {code} {meta.get('scheme_name')}: {len(df)} rows, "
          f"{df['date'].min().date()} to {df['date'].max().date()}, "
          f"latest NAV {df['nav'].iloc[-1]} -> {out}")
    time.sleep(1)       # be polite to the free API

if all_frames:
    combined = pd.concat(all_frames, ignore_index=True)
    combined.to_csv(RAW_DIR / "live_nav_all_schemes.csv", index=False)
    print(f"\nCombined file saved: {RAW_DIR / 'live_nav_all_schemes.csv'} ({len(combined)} rows)")
