-- METRIC 12: REGIME DETECTION EVALUATION
begin;

CREATE TABLE IF NOT EXISTS metric_regime_detection (
    run_id TEXT     NOT NULL REFERENCES dim_run (run_id),
    regime TEXT,
    evaluated_days INTEGER,
    reference_days INTEGER,
    predicted_days INTEGER,
    true_positive INTEGER,
    false_positive INTEGER,
    false_negative INTEGER,
    precision DOUBLE PRECISION,
    recall DOUBLE PRECISION,
    f1_score DOUBLE PRECISION,
    accuracy DOUBLE PRECISION,
    PRIMARY KEY (run_id, regime)
);
TRUNCATE TABLE metric_regime_detection;

WITH matched AS (
    SELECT
        p.run_id,
        p.trading_date,
        p.regime AS predicted_regime,
        r.reference_regime
    FROM regime_daily p
    JOIN regime_labels_reference r
      ON p.run_id = r.run_id
     AND p.trading_date = r.trading_date
),

runs AS (
    SELECT
        run_id,
        COUNT(*) AS evaluated_days,
        COUNT(*) FILTER (
            WHERE predicted_regime = reference_regime
        ) AS correct_days
    FROM matched
    GROUP BY run_id
),

classes AS (
    SELECT unnest(
        ARRAY['calm', 'normal', 'stressed']
    ) AS regime
),

metrics AS (
    SELECT
        r.run_id,
        c.regime,
        r.evaluated_days,

        COUNT(*) FILTER (
            WHERE m.reference_regime = c.regime
        ) AS reference_days,

        COUNT(*) FILTER (
            WHERE m.predicted_regime = c.regime
        ) AS predicted_days,

        COUNT(*) FILTER (
            WHERE m.predicted_regime = c.regime
              AND m.reference_regime = c.regime
        ) AS tp,

        COUNT(*) FILTER (
            WHERE m.predicted_regime = c.regime
              AND m.reference_regime <> c.regime
        ) AS fp,

        COUNT(*) FILTER (
            WHERE m.predicted_regime <> c.regime
              AND m.reference_regime = c.regime
        ) AS fn,

        r.correct_days::DOUBLE PRECISION
            / NULLIF(r.evaluated_days, 0) AS accuracy

    FROM runs r
    CROSS JOIN classes c
    JOIN matched m ON m.run_id = r.run_id
    GROUP BY r.run_id, c.regime,
             r.evaluated_days, r.correct_days
)

INSERT INTO metric_regime_detection
SELECT
    run_id,
    regime,
    evaluated_days,
    reference_days,
    predicted_days,
    tp,
    fp,
    fn,

    tp::DOUBLE PRECISION / NULLIF(tp + fp, 0),

    tp::DOUBLE PRECISION / NULLIF(tp + fn, 0),

    2.0 * tp / NULLIF(2 * tp + fp + fn, 0),

    accuracy

FROM metrics;

COMMIT;