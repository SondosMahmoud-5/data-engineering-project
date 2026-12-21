-- =========================================================
-- TASK 2: METRIC 10 - INTRADAY SHAPE
-- Index only. Input: fact_bar_1m, dim_date. Window: 2 Jan to 30 Jun 2025.
-- Output: metric_intraday, one row per run and minute of session:
--   the index's mean absolute minute return and mean volume at that minute,
--   plus the run's open and close ratios (the same on every row of a run).
--
-- minute return = LN(close / previous minute's close) inside one day
--                 (the first minute of a day has none)
-- bands (a bar takes the first band that applies):
--   open   = the first 30 minutes of the session
--   close  = the last 30 minutes before that day's close (early close included)
--   midday = bars starting from 12:00 to 13:29
-- ratios = mean |return| in open (or close) / mean |return| in midday
-- =========================================================

BEGIN;

CREATE TABLE IF NOT EXISTS metric_intraday (
    run_id                   TEXT     NOT NULL REFERENCES dim_run (run_id),
    minute_of_session        INTEGER  NOT NULL REFERENCES dim_time (minute_of_session),
    days                     INTEGER  NOT NULL,      -- days that have a return at this minute
    mean_abs_minute_return   DOUBLE PRECISION,
    mean_volume              DOUBLE PRECISION,
    open_ratio               DOUBLE PRECISION,       -- per run (repeated on each row)
    close_ratio              DOUBLE PRECISION,       -- per run (repeated on each row)
    PRIMARY KEY (run_id, minute_of_session)
);

TRUNCATE TABLE metric_intraday;

WITH minute_returns AS (
    SELECT
        b.run_id,
        b.trading_date,
        b.minute_of_session,
        b.bar_start_local,
        b.volume,
        d.session_minutes,

        LN(
            b.close / LAG(b.close) OVER (
                PARTITION BY b.run_id, b.trading_date
                ORDER BY b.minute_of_session
            )
        ) AS minute_return                               -- NULL on the first minute of a day

    FROM fact_bar_1m b
    JOIN dim_date d ON d.date = b.trading_date

    WHERE b.security_id = 'SEC_INDEX'
      AND b.trading_date <= '2025-06-30'
),

classified_minutes AS (
    SELECT
        run_id,
        minute_of_session,
        volume,
        ABS(minute_return) AS abs_return,

        CASE
            WHEN minute_of_session < 30                     THEN 'open'
            WHEN minute_of_session >= session_minutes - 30  THEN 'close'
            WHEN bar_start_local::TIME >= TIME '12:00'
             AND bar_start_local::TIME <  TIME '13:30'      THEN 'midday'
            ELSE NULL
        END AS intraday_band

    FROM minute_returns
),

ratios AS (                                                 -- one row per run
    SELECT
        run_id,

        AVG(abs_return) FILTER (WHERE intraday_band = 'open')
          / NULLIF(AVG(abs_return) FILTER (WHERE intraday_band = 'midday'), 0)
          AS open_ratio,

        AVG(abs_return) FILTER (WHERE intraday_band = 'close')
          / NULLIF(AVG(abs_return) FILTER (WHERE intraday_band = 'midday'), 0)
          AS close_ratio

    FROM classified_minutes
    GROUP BY run_id
),

per_minute AS (                                             -- one row per run and minute
    SELECT
        run_id,
        minute_of_session,
        COUNT(abs_return) AS days,
        AVG(abs_return)   AS mean_abs_minute_return,
        AVG(volume)       AS mean_volume

    FROM classified_minutes
    GROUP BY run_id, minute_of_session
)

INSERT INTO metric_intraday
SELECT
    m.run_id,
    m.minute_of_session,
    m.days,
    m.mean_abs_minute_return,
    m.mean_volume,
    r.open_ratio,
    r.close_ratio

FROM per_minute m
JOIN ratios r USING (run_id);

COMMIT;