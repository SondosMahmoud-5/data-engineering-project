-- =====================================================================
-- warehouse_checks.sql
-- Extra checks run by hand in Adminer after load_warehouse.py.
-- =====================================================================


-- CHECK 1: row counts of the fact tables
SELECT 'fact_bar_1m' AS tbl, COUNT(*) FROM fact_bar_1m
UNION ALL SELECT 'fact_bar_daily', COUNT(*) FROM fact_bar_daily
UNION ALL SELECT 'fact_vendor_daily', COUNT(*) FROM fact_vendor_daily
UNION ALL SELECT 'fact_event', COUNT(*) FROM fact_event
UNION ALL SELECT 'fact_rejected_record', COUNT(*) FROM fact_rejected_record;


-- CHECK 2: rejects by file and reason
SELECT source_file, reason, COUNT(*) AS n
FROM fact_rejected_record
GROUP BY source_file, reason
ORDER BY source_file, reason;

-- CHECK 3: the daily bars keep all the volume of the minute bars
SELECT (SELECT SUM(volume) FROM fact_bar_1m)    AS volume_1m,
       (SELECT SUM(volume) FROM fact_bar_daily) AS volume_daily;


-- CHECK 4: why metric 3 differs from Milestone 1
-- 4a. days exactly $0.01 away from the vendor (result: 22)
SELECT COUNT(*) AS days_exactly_one_cent
FROM fact_bar_daily d
JOIN fact_vendor_daily v
  ON v.run_id = d.run_id AND v.security_id = d.security_id AND v.trading_date = d.trading_date
WHERE GREATEST(ABS(d.open * d.adj_close / d.close - v.open),
               ABS(d.high * d.adj_close / d.close - v.high),
               ABS(d.low  * d.adj_close / d.close - v.low),
               ABS(d.adj_close - v.close)) = 0.01;

-- 4b. metric 3 redone with Python-style numbers (float8), to compare with M1's 10,747
SELECT COUNT(*) AS matched_like_python
FROM fact_bar_daily d
JOIN fact_vendor_daily v
  ON v.run_id = d.run_id AND v.security_id = d.security_id AND v.trading_date = d.trading_date
WHERE COALESCE(GREATEST(
        ABS(d.open::float8 * d.adj_close::float8 / d.close::float8 - v.open::float8),
        ABS(d.high::float8 * d.adj_close::float8 / d.close::float8 - v.high::float8),
        ABS(d.low::float8  * d.adj_close::float8 / d.close::float8 - v.low::float8),
        ABS(d.adj_close::float8 - v.close::float8)), 0) <= 0.01;



-- CHECK 5: row counts of the task2
SELECT 'regime_daily' AS tbl, COUNT(*) FROM regime_daily
UNION ALL SELECT 'metric_volatility', COUNT(*) FROM metric_volatility
UNION ALL SELECT 'metric_index_daily', COUNT(*) FROM metric_index_daily
UNION ALL SELECT 'metric_intraday', COUNT(*) FROM metric_intraday
UNION ALL SELECT 'metric_correlation_regime', COUNT(*) FROM metric_correlation_regime
UNION ALL SELECT 'regime_labels_reference', COUNT(*) FROM regime_labels_reference
UNION ALL SELECT 'metric_regime_detection', COUNT(*) FROM metric_regime_detection
UNION ALL SELECT 'run_certification', COUNT(*) FROM run_certification;


-- CHECK 6: certification run
SELECT run_id, stylized_fact, measured_value, passed, certified
FROM run_certification
ORDER BY run_id, stylized_fact;