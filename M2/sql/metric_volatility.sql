
-- ==================================================
-- TASK 2: METRICS 5 AND 6
-- Annualised realised and Parkinson volatility
-- One row per run and security
-- ==================================================

BEGIN;

CREATE TABLE IF NOT EXISTS metric_volatility (
    run_id TEXT NOT NULL REFERENCES dim_run(run_id),
    security_id TEXT NOT NULL REFERENCES dim_symbol(security_id),
    days INTEGER NOT NULL,
    range_days INTEGER NOT NULL,
    realised_volatility NUMERIC,
    parkinson_volatility NUMERIC,
    parkinson_to_realised_ratio NUMERIC,
    PRIMARY KEY (run_id, security_id)
);

TRUNCATE TABLE metric_volatility;

WITH volatility_calculation AS (
    SELECT
        run_id,
        security_id,

        COUNT(daily_log_return)::INTEGER AS days,

        COUNT(*)::INTEGER AS range_days,

        STDDEV_SAMP(daily_log_return)
            * SQRT(252::NUMERIC) AS realised_volatility,

        SQRT(
            AVG(
                POWER(LN(high / low), 2)
            ) / (4 * LN(2::NUMERIC))
        ) * SQRT(252::NUMERIC) AS parkinson_volatility

    FROM v_daily_returns

    GROUP BY run_id, security_id
)

INSERT INTO metric_volatility (
    run_id,
    security_id,
    days,
    range_days,
    realised_volatility,
    parkinson_volatility,
    parkinson_to_realised_ratio
)

SELECT
    run_id,
    security_id,
    days,
    range_days,
    realised_volatility,
    parkinson_volatility,

    parkinson_volatility /
        NULLIF(realised_volatility, 0)

FROM volatility_calculation;

commit;
