
-- TASK 2: DAILY RETURNS
-- Input: fact_bar_daily
-- Output: v_daily_returns

CREATE OR REPLACE VIEW v_daily_returns AS

SELECT
    run_id,
    security_id,
    trading_date,
    high,
    low,
    adj_close,

    LN(
        adj_close /
        LAG(adj_close) OVER (
            PARTITION BY run_id, security_id
            ORDER BY trading_date
        )
    ) AS daily_log_return

FROM fact_bar_daily;
