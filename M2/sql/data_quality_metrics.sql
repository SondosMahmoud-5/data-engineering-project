-- =====================================================================
-- data_quality_metrics.sql  (simple version)
-- The 4 Milestone 1 quality metrics, recomputed in SQL, one row per run.
-- At the end, one 'ALL' row per metric adds the runs together
-- (that row is the one to compare with M1's metrics.csv).
-- =====================================================================

BEGIN;

CREATE TABLE IF NOT EXISTS data_quality_metrics (
    run_id       TEXT NOT NULL,
    metric       TEXT NOT NULL,
    value        NUMERIC,
    numerator    BIGINT,
    denominator  BIGINT,
    policy       TEXT,
    PRIMARY KEY (run_id, metric)
);

TRUNCATE data_quality_metrics;


-- =====================================================================
-- METRIC 1: bar completeness = accepted bars / expected bars
-- =====================================================================
INSERT INTO data_quality_metrics
WITH expected AS (            -- every run x every security listed that day x every trading day
    SELECT r.run_id, s.security_id, d.date, d.session_minutes AS minutes
    FROM dim_date d
    CROSS JOIN dim_run r
    JOIN dim_symbol s
      ON s.is_index
      OR (d.date >= s.listing_date AND (s.delisting_date IS NULL OR d.date < s.delisting_date))
    WHERE d.is_trading_day AND d.date <= '2025-06-30'
),
halts AS (                    -- halted minutes are not expected
    SELECT security_id, event_date AS date, halt_duration_minutes AS minutes
    FROM fact_event
    WHERE event_type = 'halt'
),
accepted AS (                 -- the bars we have
    SELECT run_id, security_id, trading_date AS date, COUNT(*) AS bars
    FROM fact_bar_1m
    GROUP BY run_id, security_id, trading_date
)
SELECT e.run_id,
       '1 bar_completeness',
       SUM(COALESCE(a.bars, 0))::NUMERIC / SUM(e.minutes - COALESCE(h.minutes, 0)),
       SUM(COALESCE(a.bars, 0)),
       SUM(e.minutes - COALESCE(h.minutes, 0)),
       'accepted bars / expected bars (session minutes x listed securities + index, minus halts)'
FROM expected e
LEFT JOIN halts    h ON h.security_id = e.security_id AND h.date = e.date
LEFT JOIN accepted a ON a.run_id = e.run_id AND a.security_id = e.security_id AND a.date = e.date
GROUP BY e.run_id;


-- =====================================================================
-- METRIC 2: OHLC validity = valid bars / bars checked
-- checked = accepted bars + bars rejected at the price checks (prices read
--           from raw_payload), without bars that have a missing price
-- =====================================================================
INSERT INTO data_quality_metrics
WITH rejected AS (            -- 1. cut the rejected bars' text into pieces
    -- raw_payload = "run_id=RUN-2025A; ticker=ABC; ts=...; open=10.5; high=11.0; low=9.8; close=nan; ..."
    -- split_part(raw_payload, '; ', 4)       -> 'open=10.5'   (the 4th piece)
    -- split_part('open=10.5', '=', 2)         -> '10.5'        (the part after =)
    SELECT split_part(split_part(raw_payload, '; ', 1), '=', 2) AS run_id,
           split_part(split_part(raw_payload, '; ', 4), '=', 2) AS open,
           split_part(split_part(raw_payload, '; ', 5), '=', 2) AS high,
           split_part(split_part(raw_payload, '; ', 6), '=', 2) AS low,
           split_part(split_part(raw_payload, '; ', 7), '=', 2) AS close
    FROM fact_rejected_record
    WHERE source_file = 'bars_1m.parquet'
      AND reason IN ('INVALID_OHLC', 'INVALID_NUMERIC_RANGE', 'MISSING_REQUIRED_FIELD')
),
checked AS (                  -- 2. accepted bars + rejected bars whose 4 prices are real numbers
    SELECT run_id, open, high, low, close
    FROM fact_bar_1m
    UNION ALL
    SELECT run_id, open::NUMERIC, high::NUMERIC, low::NUMERIC, close::NUMERIC
    FROM rejected
    WHERE open  ~ '^-?[0-9.]+$'          -- a missing price ("nan") is dropped here
      AND high  ~ '^-?[0-9.]+$'
      AND low   ~ '^-?[0-9.]+$'
      AND close ~ '^-?[0-9.]+$'
)
SELECT run_id,
       '2 ohlc_validity_rate',
       COUNT(*) FILTER (WHERE low <= LEAST(open, close) AND high >= GREATEST(open, close)
                          AND LEAST(open, high, low, close) > 0)::NUMERIC / COUNT(*),
       COUNT(*) FILTER (WHERE low <= LEAST(open, close) AND high >= GREATEST(open, close)
                          AND LEAST(open, high, low, close) > 0),
       COUNT(*),
       'valid = low <= min(open,close), high >= max(open,close), all prices > 0; missing prices excluded'
FROM checked
GROUP BY run_id;


-- =====================================================================
-- METRIC 3: reconciliation = matched days / days in both sources
-- matched = every OHLC difference (split-adjusted) <= $0.01
-- =====================================================================
INSERT INTO data_quality_metrics
WITH compared AS (
    SELECT d.run_id,
           GREATEST(ABS(d.open * d.adj_close / d.close - v.open),     -- adj_close / close = adj_factor
                    ABS(d.high * d.adj_close / d.close - v.high),
                    ABS(d.low  * d.adj_close / d.close - v.low),
                    ABS(d.adj_close                    - v.close)) AS biggest_diff
    FROM fact_bar_daily d
    JOIN fact_vendor_daily v
      ON v.run_id = d.run_id AND v.security_id = d.security_id AND v.trading_date = d.trading_date
)
SELECT run_id,
       '3 minute_to_daily_reconciliation_rate',
       COUNT(*) FILTER (WHERE COALESCE(biggest_diff, 0) <= 0.01)::NUMERIC / COUNT(*),
       COUNT(*) FILTER (WHERE COALESCE(biggest_diff, 0) <= 0.01),
       COUNT(*),
       'days in both sources whose split-adjusted daily OHLC is within $0.01 of the vendor'
FROM compared
GROUP BY run_id;


-- =====================================================================
-- METRIC 4a: rejected rate = rejected bars / received bars
-- =====================================================================
INSERT INTO data_quality_metrics
WITH bars AS (
    SELECT run_id, 0 AS is_rejected FROM fact_bar_1m
    UNION ALL
    SELECT split_part(split_part(raw_payload, '; ', 1), '=', 2), 1    -- the run, from the payload text
    FROM fact_rejected_record
    WHERE source_file = 'bars_1m.parquet'
)
SELECT run_id,
       '4a rejected_record_rate',
       SUM(is_rejected)::NUMERIC / COUNT(*),
       SUM(is_rejected),
       COUNT(*),
       'rejected rows of bars_1m.parquet / all rows received (accepted + rejected)'
FROM bars
GROUP BY run_id;


-- =====================================================================
-- METRIC 4b: late rate = late accepted bars / accepted bars
-- =====================================================================
INSERT INTO data_quality_metrics
SELECT run_id,
       '4b late_record_rate',
       COUNT(*) FILTER (WHERE lateness_s > 60)::NUMERIC / COUNT(*),
       COUNT(*) FILTER (WHERE lateness_s > 60),
       COUNT(*),
       'accepted bars received more than 60 s after the bar''s end; late bars are kept'
FROM fact_bar_1m
GROUP BY run_id;


-- =====================================================================
-- ALL: add the runs together (compare these rows with M1's metrics.csv)
-- =====================================================================
INSERT INTO data_quality_metrics
SELECT 'ALL',
       metric,
       SUM(numerator)::NUMERIC / SUM(denominator),
       SUM(numerator),
       SUM(denominator),
       MAX(policy)
FROM data_quality_metrics
GROUP BY metric;

COMMIT;