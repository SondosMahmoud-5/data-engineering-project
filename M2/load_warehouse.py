import glob
import json
import sys
import pandas as pd
from sqlalchemy import create_engine, text
import os
# ---------- STEP 0: settings ----------

USER = os.getenv("DB_USER", "root")
PASSWORD = os.getenv("DB_PASSWORD", "root")
HOST = os.getenv("DB_HOST", "localhost")  # "db" inside Docker
PORT = os.getenv("DB_PORT", "5432")
DATABASE = os.getenv("DB_NAME", "marketsim")
PACK = os.getenv("PACK", "../data/")  # folder with symbols.csv, sim_runs.json, ...
M1_OUT = os.getenv(
    "M1_OUT", "m1_output/"
)  # Milestone 1 output: canonical_bars_*.parquet, rejects.csv, metrics.csv

# our Milestone 1 module (reused for the ticker -> security_id matching)
sys.path.append("airflow/dags/marketsim")
import clean_marketsim as cm

# the connection to the database
engine = create_engine(
    f"postgresql+psycopg2://{USER}:{PASSWORD}@{HOST}:{PORT}/{DATABASE}"
)


# ---------- The ONLY helper: empty a table, then fill it ----------
def load(df, table):
    with engine.begin() as conn:  # 1. start one transaction
        conn.execute(text(f"TRUNCATE {table} CASCADE"))  # 2. empty the table
        df.to_sql(
            table,
            conn,
            if_exists="append",
            index=False,  # 3. add the rows
            chunksize=10_000,
            method="multi",
        )  #    (in batches: faster)
    print(table, ":", len(df), "rows loaded")


# =====================================================================
# DIMENSIONS
# =====================================================================

# ---------- STEP 1: dim_run (from sim_runs.json) ----------
runs = json.load(open(PACK + "sim_runs.json"))

# RUN-2025B appears twice (same settings, exported on 2 and 3 July):
# keep only the most recent export of each run
runs_sorted = sorted(runs, key=lambda r: r["created_at"])  # oldest first
latest = {}
for r in runs_sorted:
    latest[r["run_id"]] = r  # a later copy replaces an earlier one
runs = list(latest.values())

rows = []  # an empty list: one item per run
for r in runs:  # for each run
    p = r["parameters"]  # shortcut to the settings box
    row = {
        "run_id": r["run_id"],
        "config_version": r["config_version"],
        "created_at": r["created_at"],
        "seed": r["seed"],
        "window_start": r["window"]["start"],
        "window_end": r["window"]["end"],
        "n_stocks": r["universe"]["stocks"],
        "sigma_annual": p["volatility"]["sigma_annual"],
        "variance_mult_calm": p["climate"]["variance_multiplier"][0],
        "variance_mult_normal": p["climate"]["variance_multiplier"][1],
        "variance_mult_stressed": p["climate"]["variance_multiplier"][2],
        "news_alpha": p["news_memory"]["alpha"],
        "news_beta": p["news_memory"]["beta"],
        "news_gamma": p["news_memory"]["gamma"],
        "intraday_open_boost": p["intraday"]["open_boost"],
        "intraday_close_boost": p["intraday"]["close_boost"],
        "shock_df": p["shocks"]["df"],
        "jump_rate_per_day": p["jumps"]["rate_per_day"],
    }
    rows.append(row)  # add this run's row to the list

dim_run = pd.DataFrame(rows)  # turn the list into a table
load(dim_run, "dim_run")


# ---------- STEP 2: dim_symbol (symbols.csv + one row for the index) ----------
symbols = pd.read_csv(PACK + "symbols.csv")
# SEC009 appears twice in symbols.csv (the second copy has a lowercase ticker
# and an uppercase name). Keep the copy whose ticker is written in capitals.
symbols["clean"] = symbols["ticker"] == symbols["ticker"].str.upper()
symbols = symbols.sort_values("clean", ascending=False)  # clean copies first
symbols = symbols.drop_duplicates("security_id", keep="first")  # one row per company
symbols = symbols.drop(columns="clean").sort_values("security_id")
print(len(symbols), "companies")  # should print 30

dim_symbol = symbols[
    [
        "security_id",
        "ticker",
        "company_name",
        "sector",
        "listing_date",
        "delisting_date",
        "shares_outstanding",
    ]
].copy()
dim_symbol["is_index"] = False

index_row = pd.DataFrame(
    [
        {
            "security_id": "SEC_INDEX",
            "ticker": "INDEX",
            "company_name": "MarketSim index",
            "is_index": True,
        }
    ]
)
# put tables on top of each other after adding a new record for index
dim_symbol = pd.concat([dim_symbol, index_row], ignore_index=True)
dim_symbol["shares_outstanding"] = dim_symbol["shares_outstanding"].astype("Int64")
load(dim_symbol, "dim_symbol")

# ---------- STEP 3: symbol_history ----------
history = pd.read_csv(PACK + "symbol_history.csv")
symbol_history = history[
    ["security_id", "change_type", "effective_date", "old_value", "new_value"]
]
# remove repeated rows
symbol_history = symbol_history.drop_duplicates(
    ["security_id", "change_type", "effective_date"]
)
load(symbol_history, "symbol_history")


# ---------- STEP 4: dim_date (exchange_calendar.csv) ----------
cal = pd.read_csv(PACK + "exchange_calendar.csv")
cal["is_trading_day"] = cal["is_trading_day"].astype(str).str.lower() == "true"


def minutes_open(row):
    if not row["is_trading_day"]:
        return 0
    o = pd.to_datetime(row["session_open"])
    c = pd.to_datetime(row["session_close"])
    return int((c - o).total_seconds() // 60)


cal["session_minutes"] = cal.apply(minutes_open, axis=1)
normal_minutes = cal.loc[cal["is_trading_day"], "session_minutes"].mode()[0]
cal["is_early_close"] = cal["is_trading_day"] & (
    cal["session_minutes"] < normal_minutes
)

dim_date = cal[
    [
        "date",
        "is_trading_day",
        "session_open",
        "session_close",
        "session_minutes",
        "is_early_close",
        "timezone",
        "note",
    ]
]
load(dim_date, "dim_date")


# ---------- STEP 5: dim_time (one row per minute of a normal day) ----------
open_time = pd.to_datetime(cal.loc[cal["is_trading_day"], "session_open"].mode()[0])

rows = []
for m in range(normal_minutes):  # 0 ... 389
    clock = open_time + pd.Timedelta(minutes=m)
    hhmm = clock.strftime("%H:%M")
    if m < 30:
        band = "open"
    elif m >= normal_minutes - 30:
        band = "close"
    elif "12:00" <= hhmm < "13:30":
        band = "midday"
    else:
        band = "other"
    rows.append({"minute_of_session": m, "clock_time": hhmm, "band": band})
dim_time = pd.DataFrame(rows)
load(dim_time, "dim_time")


# =====================================================================
# FACTS
# =====================================================================

# ---------- Ticker -> security_id: reuse our Milestone 1 functions ----------
# "periods" = which ticker each company had, from which date to which date.
# (Tickers can change, so the same ticker can mean different things at different times.)
m1_symbols, _ = cm.clean_symbols(cm.read_symbols(PACK + "symbols.csv"))
periods = cm.build_symbol_periods(
    m1_symbols, cm.read_symbol_history(PACK + "symbol_history.csv")
)

rejected = []  # rows we cannot load go here (never silently dropped)


# ---------- STEP 6: fact_bar_1m (the Milestone 1 cleaned bars) ----------
files = sorted(glob.glob(M1_OUT + "canonical_bars_*.parquet"))
bars = pd.concat([pd.read_parquet(f) for f in files], ignore_index=True)
print(len(files), "files,", len(bars), "bars")

# Milestone 1 calls the index "INDEX"; our dim_symbol uses "SEC_INDEX"
bars.loc[bars["security_id"] == "INDEX", "security_id"] = "SEC_INDEX"

load(bars, "fact_bar_1m")


# ---------- STEP 7: fact_vendor_daily (vendor_daily.csv) ----------
vendor = cm.read_vendor(PACK + "vendor_daily.csv")

# find the company that had this ticker on this date
sec = cm.link_to_periods(vendor, periods, "ticker", "date", "source_row")
vendor["security_id"] = vendor["source_row"].map(sec)
vendor.loc[vendor["ticker"] == "INDEX", "security_id"] = "SEC_INDEX"

# rows whose ticker matches no company on that date are rejected (never silently dropped)
# (checked: every vendor run_id is in dim_run and every date is in dim_date)
unknown = vendor["security_id"].isna()
rejected.append(
    cm.make_rejects(
        vendor,
        unknown,
        "UNKNOWN_SYMBOL",
        "vendor_daily.csv",
        ["run_id", "date", "ticker", "open", "high", "low", "close", "volume"],
    )
)

good = vendor[~unknown].copy()
good["source_file"] = "vendor_daily.csv"
good["trading_date"] = good["date"].dt.date
good = good.rename(columns={"ticker": "vendor_ticker"})

fact_vendor_daily = good[
    [
        "source_file",
        "source_row",
        "run_id",
        "security_id",
        "vendor_ticker",
        "trading_date",
        "open",
        "high",
        "low",
        "close",
        "volume",
    ]
]
load(fact_vendor_daily, "fact_vendor_daily")


# ---------- STEP 8: fact_event (events.json) ----------
events = cm.read_events(PACK + "events.json")  # flattened, times in UTC and local

# find the company that had this ticker at the event's time
sec = cm.link_to_periods(events, periods, "security_ticker", "time_local", "source_row")
events["security_id"] = events["source_row"].map(sec)

# events we cannot match go to the rejects (Milestone 1 dropped them silently)
unknown = events["security_id"].isna()
rejected.append(
    cm.make_rejects(
        events,
        unknown,
        "UNKNOWN_SYMBOL",
        "events.json",
        ["event_id", "type", "security_ticker", "time"],
    )
)
events = events[~unknown].copy()

# split ratio "2:1" -> 2.0 (the same rule as Milestone 1's split_factors)
parts = events["details_ratio"].str.split(":", expand=True).astype(float)
events["split_ratio"] = parts[0] / parts[1]

fact_event = pd.DataFrame(
    {
        "event_id": events["event_id"],
        "source_file": "events.json",
        "source_row": events["source_row"],
        "event_type": events["type"],
        "security_id": events["security_id"],
        "ticker_as_traded": events["security_ticker"],
        "event_time_utc": events["time_utc"],
        "event_time_local": events["time_local"],
        "event_date": events["time_local"].dt.date,
        "session": events["details_session"],
        "split_ratio": events["split_ratio"],
        "halt_duration_minutes": events["details_duration_minutes"].astype("Int64"),
    }
)
load(fact_event, "fact_event")


# ---------- STEP 9: fact_rejected_record (M1 rejects + the ones above) ----------
m1_rejects = pd.read_csv(M1_OUT + "rejects.csv")

fact_rejected_record = pd.concat([m1_rejects] + rejected, ignore_index=True)
fact_rejected_record["run_id"] = None  # not recorded by the reject helper
fact_rejected_record = fact_rejected_record[
    ["source_file", "source_row", "reason", "raw_payload", "run_id"]
]
load(fact_rejected_record, "fact_rejected_record")


# ---------- STEP 10: fact_bar_daily (built in SQL) ----------
raw = engine.raw_connection()
cur = raw.cursor()
cur.execute(open("sql/build_daily.sql").read())  # was: open("build_daily.sql")
raw.commit()
raw.close()
print("fact_bar_daily : built")


# ---------- STEP 11: data_quality_metrics (built in SQL) ----------
raw = engine.raw_connection()
cur = raw.cursor()
cur.execute(
    open("sql/data_quality_metrics.sql").read()
)  # was: open("data_quality_metrics.sql")
raw.commit()
raw.close()
print("data_quality_metrics : built")

# compare with Milestone 1: the two tables should show the same numbers
print(
    pd.read_sql(
        "SELECT metric, numerator, denominator FROM data_quality_metrics WHERE run_id = 'ALL' ORDER BY metric",
        engine,
    )
)
print(pd.read_csv(M1_OUT + "metrics.csv")[["metric", "numerator", "denominator"]])


# ---------- STEP 12: daily returns view + regime_daily (Task 2) ----------
raw = engine.raw_connection()
cur = raw.cursor()
cur.execute(
    open("sql/v_daily_returns.sql").read()
)  # 1. the view (regime_daily needs it)
cur.execute(open("sql/regime_daily.sql").read())  # 2. the regime table
raw.commit()
raw.close()
print("regime_daily & daily returns : built")

# ---------- STEP 12: daily returns view + regime_daily ----------
raw = engine.raw_connection()
cur = raw.cursor()
cur.execute(open("sql/v_daily_returns.sql").read())  # the view (every metric needs it)
cur.execute(open("sql/regime_daily.sql").read())  # the regime table
raw.commit()
raw.close()
print("regime_daily : built")


# ---------- STEP 13: metric_volatility (metrics 5, 6) ----------
raw = engine.raw_connection()
cur = raw.cursor()
cur.execute(open("sql/metric_volatility.sql").read())
raw.commit()
raw.close()
print("metric_volatility : built")


# ---------- STEP 14: metric_index_daily (metrics 7, 8, 9) ----------
raw = engine.raw_connection()
cur = raw.cursor()
cur.execute(open("sql/metric_index_daily.sql").read())
raw.commit()
raw.close()
print("metric_index_daily : built")


# ---------- STEP 15: metric_intraday (metric 10) ----------
raw = engine.raw_connection()
cur = raw.cursor()
cur.execute(open("sql/metric_intraday.sql").read())
raw.commit()
raw.close()
print("metric_intraday : built")


# ---------- STEP 16: metric_correlation_regime (metric 11, needs regime_daily) ----------
raw = engine.raw_connection()
cur = raw.cursor()
cur.execute(open("sql/metric_correlation_regime.sql").read())
raw.commit()
raw.close()
print("metric_correlation_regime : built")


# ---------- STEP 17: metric_regime_detection (metric 12, last: uses the labels) ----------
# 1. create the labels table
raw = engine.raw_connection()
cur = raw.cursor()
cur.execute(open("sql/regime_labels_reference.sql").read())
raw.commit()
raw.close()

# 2. fill it from the CSV
labels = pd.read_csv(PACK + "regime_labels.csv")
labels = labels.rename(columns={"date": "trading_date", "regime": "reference_regime"})
load(labels, "regime_labels_reference")


raw = engine.raw_connection()
cur = raw.cursor()
cur.execute(open("sql/metric_regime_detection.sql").read())
raw.commit()
raw.close()
print("metric_regime_detection : built")


# ---------- STEP 18: run_certification (the scorecard, needs all metrics above) ----------
raw = engine.raw_connection()
cur = raw.cursor()
cur.execute(open("sql/run_certification.sql").read())
raw.commit()
raw.close()
print("run_certification : built")

print("DONE")
