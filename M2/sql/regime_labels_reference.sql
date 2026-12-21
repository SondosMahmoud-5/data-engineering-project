-- =========================================================
-- REGIME LABELS (the answer key for metric 12)
-- =========================================================

CREATE TABLE IF NOT EXISTS regime_labels_reference (
    run_id            TEXT NOT NULL REFERENCES dim_run (run_id),
    trading_date      DATE NOT NULL REFERENCES dim_date (date),
    reference_regime  TEXT NOT NULL,
    PRIMARY KEY (run_id, trading_date)
);