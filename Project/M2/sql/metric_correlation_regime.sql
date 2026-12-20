
-- =========================================================
-- TASK 2: METRIC 11 - CORRELATION BY REGIME
-- 30 individual stocks; INDEX excluded
-- Minimum 5 common trading days per pair
-- Average correlations across pairs
-- =========================================================

CREATE TABLE IF NOT EXISTS metric_correlation_regime (
    run_id TEXT,
    regime TEXT,
    stock_pairs INTEGER,
    mean_pairwise_correlation DOUBLE PRECISION,
    PRIMARY KEY (run_id, regime)
);

TRUNCATE TABLE metric_correlation_regime;

WITH stock_returns AS (
    SELECT
        v.run_id,
        v.trading_date,
        v.security_id,
        v.daily_log_return,
        r.regime

    FROM v_daily_returns v

    JOIN regime_daily r
      ON v.run_id = r.run_id
     AND v.trading_date = r.trading_date

    WHERE v.security_id <> 'SEC_INDEX'
      AND v.daily_log_return IS NOT NULL
),

paired_returns AS (
    SELECT
        a.run_id,
        a.regime,
        a.trading_date,
        a.security_id AS stock_1,
        b.security_id AS stock_2,
        a.daily_log_return AS return_1,
        b.daily_log_return AS return_2

    FROM stock_returns a

    JOIN stock_returns b
      ON a.run_id = b.run_id
     AND a.trading_date = b.trading_date
     AND a.regime = b.regime
     AND a.security_id < b.security_id
),

pair_correlations AS (
    SELECT
        run_id,
        regime,
        stock_1,
        stock_2,
        COUNT(*) AS common_days,
        CORR(return_1, return_2) AS pair_correlation

    FROM paired_returns

    GROUP BY
        run_id,
        regime,
        stock_1,
        stock_2

    HAVING COUNT(*) >= 5
),

regime_correlations AS (
    SELECT
        run_id,
        regime,
        COUNT(*) AS stock_pairs,
        AVG(pair_correlation) AS mean_pairwise_correlation

    FROM pair_correlations

    WHERE pair_correlation IS NOT NULL

    GROUP BY run_id, regime
)

INSERT INTO metric_correlation_regime
SELECT
    run_id,
    regime,
    stock_pairs,
    mean_pairwise_correlation
FROM regime_correlations;
