
-- =========================================================
-- TASK 2: METRICS 7, 8 AND 9
-- Index distribution, volatility memory and leverage
-- One row per simulation run
-- =========================================================
BEGIN;

CREATE TABLE IF NOT EXISTS metric_index_daily (
    run_id TEXT PRIMARY KEY REFERENCES dim_run(run_id),
    observations INTEGER,
    skewness DOUBLE PRECISION,
    excess_kurtosis DOUBLE PRECISION,
    volatility_memory_lag1 DOUBLE PRECISION,
    volatility_memory_lag5 DOUBLE PRECISION,
    volatility_memory_lag20 DOUBLE PRECISION,
    leverage_effect DOUBLE PRECISION
);

TRUNCATE TABLE metric_index_daily;

WITH index_returns AS (
    SELECT
        run_id,
        trading_date,
        daily_log_return AS r,
        ABS(daily_log_return) AS abs_r
    FROM v_daily_returns
    WHERE security_id = 'SEC_INDEX'
),

distribution_stats AS (
    SELECT
        run_id,
        COUNT(r) AS observations,
        AVG(r) AS mean_return,
        STDDEV_POP(r) AS sd_return
    FROM index_returns
    GROUP BY run_id
),

moments AS (
    SELECT
        i.run_id,
        d.observations,

        AVG(POWER(i.r - d.mean_return, 3))
            / NULLIF(POWER(d.sd_return, 3), 0)
            AS skewness,

        AVG(POWER(i.r - d.mean_return, 4))
            / NULLIF(POWER(d.sd_return, 4), 0) - 3
            AS excess_kurtosis

    FROM index_returns i
    JOIN distribution_stats d USING (run_id)
    WHERE i.r IS NOT NULL
    GROUP BY
        i.run_id,
        d.observations,
        d.mean_return,
        d.sd_return
),

lagged_returns AS (
    SELECT
        run_id,
        trading_date,
        abs_r,

        LAG(abs_r, 1) OVER (
            PARTITION BY run_id ORDER BY trading_date
        ) AS lag1,

        LAG(abs_r, 5) OVER (
            PARTITION BY run_id ORDER BY trading_date
        ) AS lag5,

        LAG(abs_r, 20) OVER (
            PARTITION BY run_id ORDER BY trading_date
        ) AS lag20,

        LEAD(abs_r, 1) OVER (
            PARTITION BY run_id ORDER BY trading_date
        ) AS next_abs_r,

        r

    FROM index_returns
),

serial_stats AS (
    SELECT
        run_id,
        CORR(abs_r, lag1) AS volatility_memory_lag1,
        CORR(abs_r, lag5) AS volatility_memory_lag5,
        CORR(abs_r, lag20) AS volatility_memory_lag20,
        CORR(r, next_abs_r) AS leverage_effect
    FROM lagged_returns
    GROUP BY run_id
)

INSERT INTO metric_index_daily
SELECT
    m.run_id,
    m.observations,
    m.skewness,
    m.excess_kurtosis,
    s.volatility_memory_lag1,
    s.volatility_memory_lag5,
    s.volatility_memory_lag20,
    s.leverage_effect

FROM moments m
JOIN serial_stats s USING (run_id);

COMMIT;