
-- =========================================================
-- TASK 2: OWN REGIME CLASSIFICATION
-- 20-day trailing realised volatility
-- Minimum 10 valid daily returns
-- NTILE(3) separately within each run
-- =========================================================

BEGIN;

CREATE TABLE IF NOT EXISTS regime_daily (
    run_id               TEXT              NOT NULL REFERENCES dim_run (run_id),
    trading_date         DATE              NOT NULL REFERENCES dim_date (date),
    trailing_volatility  DOUBLE PRECISION  NOT NULL,
    valid_returns        INTEGER           NOT NULL,
    volatility_tertile   INTEGER           NOT NULL,
    regime               TEXT              NOT NULL,
    PRIMARY KEY (run_id, trading_date)
);

TRUNCATE TABLE regime_daily;

WITH rolling_volatility AS (
    SELECT
        run_id,
        trading_date,

        STDDEV_SAMP(daily_log_return) OVER (
            PARTITION BY run_id
            ORDER BY trading_date
            ROWS BETWEEN 19 PRECEDING AND CURRENT ROW
        )  * SQRT(252)  AS trailing_volatility,

        COUNT(daily_log_return) OVER (
            PARTITION BY run_id
            ORDER BY trading_date
            ROWS BETWEEN 19 PRECEDING AND CURRENT ROW
        ) AS valid_returns

    FROM v_daily_returns
    WHERE security_id = 'SEC_INDEX'
),

eligible_days AS (
    SELECT *
    FROM rolling_volatility
    WHERE valid_returns >= 10
      AND trailing_volatility IS NOT NULL
),

ranked_days AS (
    SELECT
        *,
        NTILE(3) OVER (
            PARTITION BY run_id
            ORDER BY trailing_volatility, trading_date
        ) AS volatility_tertile
    FROM eligible_days
)

INSERT INTO regime_daily
SELECT
    run_id,
    trading_date,
    trailing_volatility,
    valid_returns,
    volatility_tertile,

    CASE volatility_tertile
        WHEN 1 THEN 'calm'
        WHEN 2 THEN 'normal'
        WHEN 3 THEN 'stressed'
    END AS regime

FROM ranked_days;

COMMIT; 