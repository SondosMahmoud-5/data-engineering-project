-- checks.sql: 3 numbers from the dashboard, recomputed directly in SQL

-- CHECK 1 (Scorecard tab): how many runs are certified?
SELECT COUNT(DISTINCT run_id) FROM run_certification WHERE certified = true;


-- CHECK 2 (Data quality tab): how many bars were rejected in total?
SELECT COUNT(*) FROM fact_rejected_record WHERE source_file = 'bars_1m.parquet';


-- CHECK 3 (Market behaviour tab): the most volatile stock
SELECT run_id, security_id, ROUND(realised_volatility, 4)
FROM metric_volatility
WHERE security_id <> 'SEC_INDEX'
ORDER BY realised_volatility DESC
LIMIT 1;
