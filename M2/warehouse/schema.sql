-- DIMENSIONS
----------------------

-- One row per simulation run, configuration flattened into columns.
-- Source: sim_runs.json
CREATE TABLE IF NOT EXISTS dim_run (
    run_id                       TEXT        PRIMARY KEY CHECK (run_id LIKE 'RUN-%'),
    config_version               TEXT        NOT NULL,
    created_at                   TIMESTAMPTZ,
    seed                         BIGINT,
    window_start                 DATE        NOT NULL,
    window_end                   DATE        NOT NULL,
    n_stocks                     INTEGER     CHECK (n_stocks > 0),
    index_ticker                 TEXT,
    index_method                 TEXT,
    index_base_level             NUMERIC,
    sigma_annual                 NUMERIC,
    variance_mult_calm           NUMERIC,
    variance_mult_normal         NUMERIC,
    variance_mult_stressed       NUMERIC,
    transition_matrix            JSONB,       -- 3x3 matrix kept as JSON (not used in joins)
    news_alpha                   NUMERIC,
    news_beta                    NUMERIC,
    news_gamma                   NUMERIC,
    intraday_open_boost          NUMERIC,
    intraday_close_boost         NUMERIC,
    shock_distribution           TEXT,
    shock_df                     NUMERIC,
    jump_rate_per_day            NUMERIC,
    market_weight_calm           NUMERIC,
    market_weight_normal         NUMERIC,
    market_weight_stressed       NUMERIC,
    sector_share                 NUMERIC,
    CHECK (window_end >= window_start)
);

-- One row per security, plus ONE row for the index (is_index = TRUE).
-- Source: symbols.csv (+ the index row added by the loader)
CREATE TABLE IF NOT EXISTS dim_symbol (
    security_id         TEXT     PRIMARY KEY CHECK (security_id LIKE 'SEC%'),
    ticker              TEXT     NOT NULL,
    company_name        TEXT,
    sector              TEXT,
    listing_date        DATE,
    delisting_date      DATE,
    shares_outstanding  BIGINT   CHECK (shares_outstanding > 0),
    is_index            BOOLEAN  NOT NULL DEFAULT FALSE,
    CHECK (delisting_date IS NULL OR listing_date IS NULL OR delisting_date > listing_date)
);


-- Source: symbol_history.csv
-- Key: a security can change several attributes on the same day, so change_type is part of the key.
CREATE TABLE IF NOT EXISTS symbol_history (
    security_id     TEXT  NOT NULL REFERENCES dim_symbol (security_id),
    change_type     TEXT  NOT NULL ,
    effective_date  DATE  NOT NULL,                 -- first trading day the new value applies
    old_value       TEXT,
    new_value       TEXT  NOT NULL,
    PRIMARY KEY (security_id, change_type, effective_date)
);

-- Source: exchange_calendar.csv
CREATE TABLE IF NOT EXISTS dim_date (
    date             DATE     PRIMARY KEY,
    is_trading_day   BOOLEAN  NOT NULL,
    session_open     TIME,                          
    session_close    TIME,                          
    session_minutes  INTEGER  CHECK (session_minutes >= 0),
    is_early_close   BOOLEAN  NOT NULL DEFAULT FALSE,
    timezone         TEXT     NOT NULL,             -- IANA name, e.g. America/New_York
    note             TEXT,
    -- open days have both hours and open < close; closed days have none
  CHECK (
    (is_trading_day = TRUE  AND session_open IS NOT NULL AND session_close IS NOT NULL
                            AND session_close > session_open)
 OR (is_trading_day = FALSE AND session_open IS NULL AND session_close IS NULL)
)
);

-- One row per minute of the REGULAR session (minute 0 = the opening minute).
-- Built by the loader from the calendar's usual open/close hours.
-- Band rule (first that applies): open = first 30 min; close = last 30 min of a
-- regular day; midday = bars starting 12:00-13:29; other = the rest.
-- that per day using dim_date.session_close.
CREATE TABLE IF NOT EXISTS dim_time (
    minute_of_session  INTEGER  PRIMARY KEY CHECK (minute_of_session >= 0),
    clock_time         TIME     NOT NULL UNIQUE,    -- local start time of the bar
    band               TEXT     NOT NULL CHECK (band IN ('open','midday','close','other'))
);


-------------------------------------------
-- FACTS
------------------

-- Source:  Milestone 1 canoncial bar module.
CREATE TABLE IF NOT EXISTS fact_bar_1m (
    bar_id              TEXT         PRIMARY KEY,   -- run_id | security_id | bar start
    source_file         TEXT         NOT NULL,
    source_row          BIGINT       NOT NULL,
    run_id              TEXT         NOT NULL REFERENCES dim_run (run_id),
    security_id         TEXT         NOT NULL REFERENCES dim_symbol (security_id),
    ticker_as_traded    TEXT         NOT NULL,
    bar_start_local     TIMESTAMP    NOT NULL,      
    bar_start_utc       TIMESTAMPTZ  NOT NULL,
    trading_date        DATE         NOT NULL REFERENCES dim_date (date),
    minute_of_session   INTEGER      NOT NULL REFERENCES dim_time (minute_of_session),
    open                NUMERIC(14,4) NOT NULL CHECK (open  > 0),
    high                NUMERIC(14,4) NOT NULL CHECK (high  > 0),
    low                 NUMERIC(14,4) NOT NULL CHECK (low   > 0),
    close               NUMERIC(14,4) NOT NULL CHECK (close > 0),
    volume              BIGINT       NOT NULL CHECK (volume >= 0),
    adj_factor          NUMERIC      NOT NULL CHECK (adj_factor > 0),
    adj_close           NUMERIC(18,6) NOT NULL CHECK (adj_close > 0),
    received_at_utc     TIMESTAMPTZ,
    lateness_s          NUMERIC,
    quality_flags       TEXT,                       
    -- valid OHLC
    CHECK (low  <= open  AND open  <= high),
    CHECK (low  <= close AND close <= high),
    -- one bar per run, security and minute
    UNIQUE (run_id, security_id, bar_start_utc),
    UNIQUE (source_file, source_row)
);

-- One row per run, security and trading day. Derived from fact_bar_1m in SQL
CREATE TABLE IF NOT EXISTS fact_bar_daily (
    run_id            TEXT    NOT NULL REFERENCES dim_run (run_id),
    security_id       TEXT    NOT NULL REFERENCES dim_symbol (security_id),
    trading_date      DATE    NOT NULL REFERENCES dim_date (date),
    ticker_as_traded  TEXT    NOT NULL,
    open              NUMERIC(14,4) NOT NULL CHECK (open  > 0),
    high              NUMERIC(14,4) NOT NULL CHECK (high  > 0),
    low               NUMERIC(14,4) NOT NULL CHECK (low   > 0),
    close             NUMERIC(14,4) NOT NULL CHECK (close > 0),
    adj_close         NUMERIC(18,6) NOT NULL CHECK (adj_close > 0),
    volume            BIGINT  NOT NULL CHECK (volume >= 0),
    n_minutes         INTEGER NOT NULL CHECK (n_minutes > 0),
    PRIMARY KEY (run_id, security_id, trading_date),
    CHECK (low <= high)
);

-- One row per row of vendor_daily.csv, with security_id resolved
-- (the ticker as the vendor knew it ON THAT DATE).
-- Key: the vendor file may repeat rows, so provenance is the key;
--      (run_id, security_id, trading_date) is NOT declared unique on purpose.
CREATE TABLE IF NOT EXISTS fact_vendor_daily (
    source_file    TEXT     NOT NULL,
    source_row     BIGINT   NOT NULL,
    run_id         TEXT     NOT NULL REFERENCES dim_run (run_id),
    security_id    TEXT     NOT NULL REFERENCES dim_symbol (security_id),
    vendor_ticker  TEXT     NOT NULL,
    trading_date   DATE     NOT NULL REFERENCES dim_date (date),
    open           NUMERIC(14,4),
    high           NUMERIC(14,4),
    low            NUMERIC(14,4),
    close          NUMERIC(14,4),
    volume         BIGINT   CHECK (volume >= 0),
    PRIMARY KEY (source_file, source_row)
);

-- One row per corporate event. Events apply to every run (no run_id).
-- Source: events.json (flattened)
CREATE TABLE IF NOT EXISTS fact_event (
    event_id               TEXT         PRIMARY KEY CHECK (event_id LIKE 'EV%'),
    source_file            TEXT         NOT NULL,
    source_row             BIGINT       NOT NULL,
    event_type             TEXT         NOT NULL CHECK (event_type IN ('earnings','split','halt')),
    security_id            TEXT         NOT NULL REFERENCES dim_symbol (security_id),
    ticker_as_traded       TEXT         NOT NULL,
    event_time_utc         TIMESTAMPTZ  NOT NULL,
    event_time_local       TIMESTAMP    NOT NULL,   
    event_date             DATE         NOT NULL,   
    session                TEXT,                     
    split_ratio            NUMERIC      CHECK (split_ratio > 0),
    halt_duration_minutes  INTEGER      CHECK (halt_duration_minutes > 0),
    details                JSONB,                    -- the raw details object
    CHECK (event_type <> 'split' OR split_ratio IS NOT NULL),
    CHECK (event_type <> 'halt'  OR halt_duration_minutes IS NOT NULL)
);

-- One row per rejected record, from ANY source file.
-- Exactly one reason from the CLOSED enum (Dataset Description, section 4).
CREATE TABLE IF NOT EXISTS fact_rejected_record (
    source_file   TEXT    NOT NULL,
    source_row    BIGINT  NOT NULL,
    reason        TEXT    NOT NULL,
    raw_payload   TEXT    NOT NULL,                 
    run_id        TEXT,                           
    PRIMARY KEY (source_file, source_row)
);



