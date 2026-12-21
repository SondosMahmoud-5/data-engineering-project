-- ==================================================
-- TASK 2: FINAL RUN CERTIFICATION (the scorecard)
-- One row per run and stylized fact: the value, the threshold,
-- passed or not, one sentence of explanation, and whether the run is certified
-- (certified = all 5 facts passed).
-- Input: metric_index_daily, metric_intraday, metric_correlation_regime
-- ==================================================

BEGIN;

CREATE TABLE IF NOT EXISTS run_certification (
    run_id TEXT NOT NULL REFERENCES dim_run(run_id),
    stylized_fact TEXT NOT NULL,
    measured_value TEXT,
    threshold TEXT,
    passed BOOLEAN NOT NULL,
    explanation TEXT NOT NULL,
    certified BOOLEAN NOT NULL,
    PRIMARY KEY (run_id, stylized_fact)
);

TRUNCATE TABLE run_certification;

WITH facts AS (

    -- 1. Volatility memory
    SELECT
        run_id,
        'Volatility memory' AS stylized_fact,
        CONCAT(
            'Lag 1 = ', ROUND(volatility_memory_lag1::numeric, 4),
            ', Lag 5 = ', ROUND(volatility_memory_lag5::numeric, 4)
        ) AS measured_value,
        'Lag 1 >= 0.10 AND Lag 5 > 0' AS threshold,
        COALESCE(volatility_memory_lag1 >= 0.10
            AND volatility_memory_lag5 > 0, FALSE) AS passed,
        'Checks whether volatility persists over time.' AS explanation
    FROM metric_index_daily

    UNION ALL

    -- 2. Excess kurtosis
    SELECT
        run_id,
        'Excess kurtosis',
        ROUND(excess_kurtosis::numeric, 4)::text,
        '>= 2.0',
        COALESCE(excess_kurtosis >= 2.0, FALSE),
        'Checks whether extreme market movements occur more frequently than a normal distribution suggests.'
    FROM metric_index_daily

    UNION ALL

    -- 3. Leverage effect
    SELECT
        run_id,
        'Leverage effect',
        ROUND(leverage_effect::numeric, 4)::text,
        '<= -0.07',
        COALESCE(leverage_effect <= -0.07, FALSE),
        'Checks whether negative market returns are associated with higher future volatility.'
    FROM metric_index_daily

    UNION ALL

    -- 4. Intraday shape
    -- metric_intraday has one row per minute; the ratios are the same on every
    -- row of a run, so DISTINCT keeps one row per run
    SELECT
        run_id,
        'Intraday shape',
        CONCAT(
            'Opening = ', ROUND(open_ratio::numeric, 4),
            ', Closing = ', ROUND(close_ratio::numeric, 4)
        ),
        'Both ratios >= 1.05',
        COALESCE(open_ratio >= 1.05
            AND close_ratio >= 1.05, FALSE),
        'Checks whether market activity is higher at the opening and closing than midday.'
    FROM (
        SELECT DISTINCT run_id, open_ratio, close_ratio
        FROM metric_intraday
    ) intraday

    UNION ALL

    -- 5. Correlation by regime
    SELECT
        stressed.run_id,
        'Correlation by regime',
        ROUND(
            (stressed.mean_pairwise_correlation -
             calm.mean_pairwise_correlation)::numeric, 4
        )::text,
        'Stressed - Calm >= 0.05',
        COALESCE(stressed.mean_pairwise_correlation -
            calm.mean_pairwise_correlation >= 0.05, FALSE),
        'Checks whether stocks become more correlated during stressed market conditions.'
    FROM metric_correlation_regime stressed
    JOIN metric_correlation_regime calm
        ON stressed.run_id = calm.run_id
    WHERE stressed.regime = 'stressed'
      AND calm.regime = 'calm'
),

certification AS (
    SELECT
        run_id,
        BOOL_AND(passed) AS certified
    FROM facts
    GROUP BY run_id
)

INSERT INTO run_certification
SELECT
    f.run_id,
    f.stylized_fact,
    f.measured_value,
    f.threshold,
    f.passed,
    f.explanation,
    c.certified
FROM facts f
JOIN certification c USING (run_id);

COMMIT;