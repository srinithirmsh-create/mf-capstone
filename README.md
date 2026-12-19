# Capstone Project I – Mutual Fund Analytics

Day 1: Project Setup + Data Ingestion (ETL)

## Folder structure
```
mf_capstone/
├── data/raw/          <- original CSVs (the 10 given datasets + live NAV downloads)
├── data/processed/    <- cleaned data (Day 2 onwards)
├── notebooks/         <- Jupyter notebooks for exploration
├── sql/               <- SQL scripts
├── dashboard/         <- dashboard files
├── reports/           <- data quality summary and other reports
├── data_ingestion.py  <- loads and checks all CSVs, validates AMFI codes
├── live_nav_fetch.py  <- downloads live NAV from mfapi.in
└── requirements.txt   <- Python libraries needed
```

## Step-by-step (Windows)

**0. Install once:** Python 3.10+ from python.org (tick "Add Python to PATH"),
Git from git-scm.com, and VS Code (optional, recommended).

**1. Open a terminal in the project folder**
Unzip `mf_capstone`, open the folder in VS Code, then press Ctrl + ` to open the terminal.

**2. Create a virtual environment and install libraries**
```
python -m venv venv
venv\Scripts\activate
pip install -r requirements.txt
```
You should now see `(venv)` at the start of the terminal line.

**3. Add the 10 datasets**
Copy the 10 CSV files from the Bluestock portal (Project → Documents) into `data/raw/`.

**4. Run the scripts**
```
python data_ingestion.py
python live_nav_fetch.py
```
- `data_ingestion.py` prints shape, dtypes and head() for every CSV, lists anomalies,
  shows unique fund houses, categories, sub-categories and risk grades, and checks that every
  AMFI code in fund_master exists in nav_history. It saves everything to
  `reports/data_quality_summary.txt`.
- `live_nav_fetch.py` downloads NAV history for the 6 large-cap funds and saves it as CSV in `data/raw/`.

**5. Push to GitHub**
1. On github.com, create a new **empty** repository called `mf-capstone`. Don't add a README.
2. In the terminal:
```
git init
git add .
git commit -m "Day 1: Data ingestion complete"
git branch -M main
git remote add origin https://github.com/<your-username>/mf-capstone.git
git push -u origin main
```
The first time you run `git commit`, set your name and email:
`git config --global user.name "Srinithi V"` and `git config --global user.email "you@example.com"`.

**6. Submit:** paste the GitHub repo link on the Bluestock task / Submission page.

## Things worth knowing (for your write-up)
- **NAV (Net Asset Value):** the price of one unit of a mutual fund, published every business day.
- **AMFI code / scheme code:** a unique number that AMFI (Association of Mutual Funds in India)
  gives each scheme *and plan*. The same fund has different codes for Direct/Regular and Growth/IDCW.
- **Direct plan:** bought straight from the AMC, with no distributor commission, so it has a lower expense ratio than the Regular plan.
- **Scheme code correction:** 5 of the 6 codes in the task brief return different funds on mfapi.in
  (e.g. 125497 is SBI Small Cap). "Bluechip"/"Top 100" funds were renamed "Large Cap" after SEBI's
  categorisation rules, so the script uses the correct current codes. Mention this in your report.
  It shows you validated the data.
