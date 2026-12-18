-- =====================================================================
-- build_daily.sql - derive fact_bar_daily from fact_bar_1m (Task 1)
-- Idempotent: empties the table and rebuilds it in ONE transaction.
-- =====================================================================
BEGIN;

TRUNCATE fact_bar_daily;
INSERT INTO fact_bar_daily
    (run_id, security_id, trading_date, ticker_as_traded,
     open, high, low, close, adj_close, volume, n_minutes)
SELECT
    run_id,
    security_id,
    trading_date,
    (ARRAY_AGG(ticker_as_traded ORDER BY minute_of_session DESC))[1],  -- ticker of the last bar
    (ARRAY_AGG(open             ORDER BY minute_of_session ASC ))[1],  -- first open
    MAX(high),                                                         -- highest high
    MIN(low),                                                          -- lowest low
    (ARRAY_AGG(close            ORDER BY minute_of_session DESC))[1],  -- last close
    (ARRAY_AGG(adj_close        ORDER BY minute_of_session DESC))[1],  -- last adj_close
    SUM(volume),                                                       -- total volume
    COUNT(*)                                                           -- minutes present
FROM fact_bar_1m
GROUP BY run_id, security_id, trading_date;

-- Safety check: total volume must be identical. If not, the whole
-- transaction is rolled back and the old table stays as it was.
DO $$
DECLARE
    v_1m    NUMERIC := (SELECT COALESCE(SUM(volume), 0) FROM fact_bar_1m);
    v_daily NUMERIC := (SELECT COALESCE(SUM(volume), 0) FROM fact_bar_daily);
BEGIN
    IF v_1m <> v_daily THEN
        RAISE EXCEPTION 'Volume mismatch: fact_bar_1m=% fact_bar_daily=%', v_1m, v_daily;
    END IF;
END $$;

COMMIT;
