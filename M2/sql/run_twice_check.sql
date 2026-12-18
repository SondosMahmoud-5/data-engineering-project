
SELECT 'dim_run' AS table_name,  COUNT(*) AS n_rows,  SUM(n_stocks) AS checksum  FROM dim_run
UNION ALL SELECT 'dim_symbol',            COUNT(*),  SUM(shares_outstanding)    FROM dim_symbol
UNION ALL SELECT 'symbol_history',        COUNT(*),  0                          FROM symbol_history
UNION ALL SELECT 'dim_date',              COUNT(*),  SUM(session_minutes)       FROM dim_date
UNION ALL SELECT 'dim_time',              COUNT(*),  SUM(minute_of_session)     FROM dim_time
UNION ALL SELECT 'fact_bar_1m',           COUNT(*),  SUM(volume)                FROM fact_bar_1m
UNION ALL SELECT 'fact_bar_daily',        COUNT(*),  SUM(volume)                FROM fact_bar_daily
UNION ALL SELECT 'fact_vendor_daily',     COUNT(*),  SUM(volume)                FROM fact_vendor_daily
UNION ALL SELECT 'fact_event',            COUNT(*),  SUM(source_row)            FROM fact_event
UNION ALL SELECT 'fact_rejected_record',  COUNT(*),  SUM(source_row)            FROM fact_rejected_record
UNION ALL SELECT 'data_quality_metrics',  COUNT(*),  SUM(numerator)             FROM data_quality_metrics
ORDER BY table_name;