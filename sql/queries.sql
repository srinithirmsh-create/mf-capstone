-- =====================================================================
-- Bluestock Mutual Fund Analytics - 10 analytical SQL queries
-- Database: data/db/bluestock_mf.db   (schema: sql/schema.sql)
-- Run all of them with:  python scripts/run_queries.py
-- =====================================================================

-- Q1. Top 5 funds by AUM (Rs crore)
SELECT f.scheme_name,
       f.fund_house,
       f.sub_category,
       p.aum_crore
FROM fact_performance p
JOIN dim_fund f ON f.amfi_code = p.amfi_code
ORDER BY p.aum_crore DESC
LIMIT 5;

-- Q2. Average NAV per month for each fund (first 24 rows shown)
SELECT f.scheme_name,
       d.year_month,
       ROUND(AVG(n.nav), 4) AS avg_nav
FROM fact_nav n
JOIN dim_fund f ON f.amfi_code = n.amfi_code
JOIN dim_date d ON d.date = n.date
GROUP BY f.scheme_name, d.year_month
ORDER BY f.scheme_name, d.year_month
LIMIT 24;

-- Q3. Industry SIP inflow - year-on-year growth (calendar year totals)
WITH yearly AS (
    SELECT SUBSTR(month, 1, 4) AS year,
           SUM(sip_inflow_crore) AS sip_inflow_crore
    FROM fact_sip_inflows
    GROUP BY SUBSTR(month, 1, 4)
)
SELECT year,
       sip_inflow_crore,
       LAG(sip_inflow_crore) OVER (ORDER BY year) AS prev_year_crore,
       ROUND(100.0 * (sip_inflow_crore - LAG(sip_inflow_crore) OVER (ORDER BY year))
             / LAG(sip_inflow_crore) OVER (ORDER BY year), 2) AS yoy_growth_pct
FROM yearly
ORDER BY year;

-- Q4. Transactions by state (count and amount, all transaction types)
SELECT state,
       COUNT(*)                          AS transactions,
       COUNT(DISTINCT investor_id)       AS investors,
       ROUND(SUM(amount_inr) / 1e7, 2)   AS total_amount_crore
FROM fact_transactions
GROUP BY state
ORDER BY total_amount_crore DESC;

-- Q5. Funds with expense ratio below 1%
SELECT f.scheme_name,
       f.plan,
       f.sub_category,
       f.expense_ratio_pct
FROM dim_fund f
WHERE f.expense_ratio_pct < 1
ORDER BY f.expense_ratio_pct;

-- Q6. Direct vs Regular plan - average expense ratio and 3-year return
SELECT f.plan,
       COUNT(*)                            AS schemes,
       ROUND(AVG(f.expense_ratio_pct), 2)  AS avg_expense_ratio_pct,
       ROUND(AVG(p.return_3yr_pct), 2)     AS avg_return_3yr_pct
FROM dim_fund f
JOIN fact_performance p ON p.amfi_code = f.amfi_code
GROUP BY f.plan;

-- Q7. Best fund in each sub-category by 3-year return
WITH ranked AS (
    SELECT f.sub_category,
           f.scheme_name,
           p.return_3yr_pct,
           p.sharpe_ratio,
           RANK() OVER (PARTITION BY f.sub_category ORDER BY p.return_3yr_pct DESC) AS rnk
    FROM fact_performance p
    JOIN dim_fund f ON f.amfi_code = p.amfi_code
)
SELECT sub_category, scheme_name, return_3yr_pct, sharpe_ratio
FROM ranked
WHERE rnk = 1
ORDER BY return_3yr_pct DESC;

-- Q8. Transaction mix: SIP vs Lumpsum vs Redemption
SELECT transaction_type,
       COUNT(*)                                                     AS transactions,
       ROUND(SUM(amount_inr) / 1e7, 2)                              AS amount_crore,
       ROUND(100.0 * COUNT(*) / (SELECT COUNT(*) FROM fact_transactions), 1) AS share_of_count_pct,
       ROUND(AVG(amount_inr), 0)                                    AS avg_amount_inr
FROM fact_transactions
GROUP BY transaction_type
ORDER BY amount_crore DESC;

-- Q9. Average SIP amount by age group and city tier
SELECT age_group,
       city_tier,
       COUNT(*)                   AS sip_transactions,
       ROUND(AVG(amount_inr), 0)  AS avg_sip_amount_inr
FROM fact_transactions
WHERE transaction_type = 'SIP'
GROUP BY age_group, city_tier
ORDER BY age_group, city_tier;

-- Q10. Fund-house AUM growth: first vs latest quarter in the data
WITH bounds AS (
    SELECT MIN(date) AS first_date, MAX(date) AS last_date FROM fact_aum
)
SELECT a.fund_house,
       a.aum_lakh_crore                                            AS aum_first_lakh_crore,
       b.aum_lakh_crore                                            AS aum_latest_lakh_crore,
       ROUND(100.0 * (b.aum_lakh_crore - a.aum_lakh_crore) / a.aum_lakh_crore, 1) AS growth_pct
FROM fact_aum a
JOIN fact_aum b ON b.fund_house = a.fund_house
JOIN bounds   ON a.date = bounds.first_date AND b.date = bounds.last_date
ORDER BY growth_pct DESC;
