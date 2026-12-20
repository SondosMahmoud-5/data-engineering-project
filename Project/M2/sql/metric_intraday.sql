
-- =========================================================
-- TASK 2: METRIC 10 - INTRADAY SHAPE
-- Index only
-- Opening: first 30 available minutes
-- Closing: last 30 available minutes
-- Midday: 12:00 to 13:29
-- =========================================================

CREATE TABLE IF NOT EXISTS metric_intraday (
    run_id TEXT PRIMARY KEY REFERENCES dim_run(run_id),
    opening_mean_abs_return DOUBLE PRECISION,
    midday_mean_abs_return DOUBLE PRECISION,
    closing_mean_abs_return DOUBLE PRECISION,
    opening_ratio DOUBLE PRECISION,
    closing_ratio DOUBLE PRECISION
);

TRUNCATE TABLE metric_intraday;

WITH minute_returns AS (
    SELECT
        run_id,
        trading_date,
        bar_start_local,
        close,

        LN(
            close / NULLIF(
                LAG(close) OVER (
                    PARTITION BY run_id, security_id, trading_date
                    ORDER BY bar_start_local
                ), 0
            )
        ) AS minute_return,

        ROW_NUMBER() OVER (
            PARTITION BY run_id, security_id, trading_date
            ORDER BY bar_start_local
        ) AS first_position,

        ROW_NUMBER() OVER (
            PARTITION BY run_id, security_id, trading_date
            ORDER BY bar_start_local DESC
        ) AS last_position

    FROM fact_bar_1m
    WHERE security_id = 'SEC_INDEX'
),

classified_minutes AS (
    SELECT
        run_id,
        ABS(minute_return) AS abs_return,

        CASE
            WHEN first_position <= 30 THEN 'opening'
            WHEN last_position <= 30 THEN 'closing'
            WHEN bar_start_local::TIME >= TIME '12:00'
             AND bar_start_local::TIME < TIME '13:30'
                THEN 'midday'
            ELSE NULL
        END AS intraday_band

    FROM minute_returns
),

aggregated AS (
    SELECT
        run_id,

        AVG(abs_return) FILTER (
            WHERE intraday_band = 'opening'
        ) AS opening_mean_abs_return,

        AVG(abs_return) FILTER (
            WHERE intraday_band = 'midday'
        ) AS midday_mean_abs_return,

        AVG(abs_return) FILTER (
            WHERE intraday_band = 'closing'
        ) AS closing_mean_abs_return

    FROM classified_minutes
    GROUP BY run_id
)

INSERT INTO metric_intraday
SELECT
    run_id,
    opening_mean_abs_return,
    midday_mean_abs_return,
    closing_mean_abs_return,

    opening_mean_abs_return /
        NULLIF(midday_mean_abs_return, 0),

    closing_mean_abs_return /
        NULLIF(midday_mean_abs_return, 0)

FROM aggregated;
