"""Load steps of the warehouse

The code of load_warehouse.py, split into functions
each DAG task does one thing: load the dimensions, load the facts, run one SQL file.

"""

import glob
import json

import pandas as pd
from sqlalchemy import text

from marketsim import clean_marketsim as cm


# ---------- helpers ----------
def load(engine, df, table):
    """Empty a table, then fill it, in one transaction"""
    with engine.begin() as conn:  # 1. start one transaction
        conn.execute(text(f"TRUNCATE {table} CASCADE"))  # 2. empty the table
        df.to_sql(
            table,
            conn,
            if_exists="append",  # 3. add the rows
            index=False,
            chunksize=10_000,  #    (in batches: faster)
            method="multi",
        )
    print(table, ":", len(df), "rows loaded")
    return len(df)


def run_sql_file(engine, path):
    """Run one SQL file in one transaction """
    with open(path) as f:
        sql = f.read()
    with engine.begin() as conn:
        conn.execute(text(sql))
    print(path, ": done")


def count(engine, sql):
    """Run a query that returns one number """
    return int(pd.read_sql(text(sql), engine).iloc[0, 0])



# DIMENSIONS (load_warehouse.py steps 1 to 5)

def load_dimensions(engine, pack):
    rows = 0

    # ---------- STEP 1: dim_run (from sim_runs.json) ----------
    with open(pack + "sim_runs.json") as f:
        runs = json.load(f)

    # RUN-2025B appears twice (same settings, exported on 2 and 3 July):
    # keep only the most recent export of each run
    runs_sorted = sorted(runs, key=lambda r: r["created_at"])  # oldest first
    latest = {}
    for r in runs_sorted:
        latest[r["run_id"]] = r  # a later copy replaces an earlier one
    runs = list(latest.values())

    run_rows = []  # one item per run
    for r in runs:
        p = r["parameters"]  # shortcut to the settings box
        run_rows.append(
            {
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
        )
    rows += load(engine, pd.DataFrame(run_rows), "dim_run")

    # ---------- STEP 2: dim_symbol (symbols.csv) ----------
    symbols = pd.read_csv(pack + "symbols.csv")
    # SEC009 appears twice (the second copy has a lowercase ticker):
    # keep the copy whose ticker is written in capitals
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
    dim_symbol = pd.concat([dim_symbol, index_row], ignore_index=True)
    dim_symbol["shares_outstanding"] = dim_symbol["shares_outstanding"].astype("Int64")
    rows += load(engine, dim_symbol, "dim_symbol")

    # ---------- STEP 3: symbol_history ----------
    history = pd.read_csv(pack + "symbol_history.csv")
    symbol_history = history[
        ["security_id", "change_type", "effective_date", "old_value", "new_value"]
    ]
    symbol_history = symbol_history.drop_duplicates(
        ["security_id", "change_type", "effective_date"]
    )
    rows += load(engine, symbol_history, "symbol_history")

    # ---------- STEP 4: dim_date (exchange_calendar.csv) ----------
    cal = pd.read_csv(pack + "exchange_calendar.csv")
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
    rows += load(engine, dim_date, "dim_date")

    # ---------- STEP 5: dim_time ----------
    open_time = pd.to_datetime(cal.loc[cal["is_trading_day"], "session_open"].mode()[0])
    time_rows = []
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
        time_rows.append({"minute_of_session": m, "clock_time": hhmm, "band": band})
    rows += load(engine, pd.DataFrame(time_rows), "dim_time")

    return rows


# =====================================================================
# FACTS (load_warehouse.py steps 6 to 9)
# =====================================================================
def load_facts(engine, pack, bars_dir):
    rows = 0

    # Ticker -> security_id
    m1_symbols, _ = cm.clean_symbols(cm.read_symbols(pack + "symbols.csv"))
    periods = cm.build_symbol_periods(
        m1_symbols, cm.read_symbol_history(pack + "symbol_history.csv")
    )
    rejected = []  # rows we cannot load go here (never silently dropped)

    # ---------- STEP 6: fact_bar_1m ----------
    # One run's file at a time, all in ONE transaction: the table is still emptied and
    # filled completely or not at all, but only about a third of the bars is in memory at once.
    files = sorted(glob.glob(bars_dir + "canonical_bars_*.parquet"))
    n_bars = 0
    with engine.begin() as conn:
        conn.execute(text("TRUNCATE fact_bar_1m CASCADE"))
        for f in files:
            bars = pd.read_parquet(f)
            
            bars.loc[bars["security_id"] == "INDEX", "security_id"] = "SEC_INDEX"
            bars.to_sql(
                "fact_bar_1m",
                conn,
                if_exists="append",
                index=False,
                chunksize=10_000,
                method="multi",
            )
            n_bars += len(bars)
            print(f, ":", len(bars), "bars")
            del bars  # free this file's memory before reading the next one
    print(len(files), "files,", n_bars, "bars")
    print("fact_bar_1m :", n_bars, "rows loaded")
    rows += n_bars

    # ---------- STEP 7: fact_vendor_daily (vendor_daily.csv) ----------
    vendor = cm.read_vendor(pack + "vendor_daily.csv")
    sec = cm.link_to_periods(vendor, periods, "ticker", "date", "source_row")
    vendor["security_id"] = vendor["source_row"].map(sec)
    vendor.loc[vendor["ticker"] == "INDEX", "security_id"] = "SEC_INDEX"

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
    rows += load(engine, fact_vendor_daily, "fact_vendor_daily")

    # ---------- STEP 8: fact_event (events.json) ----------
    events = cm.read_events(pack + "events.json")
    sec = cm.link_to_periods(events, periods, "security_ticker", "time_local", "source_row")
    events["security_id"] = events["source_row"].map(sec)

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
    rows += load(engine, fact_event, "fact_event")

    # ---------- STEP 9: fact_rejected_record ----------
    m1_rejects = pd.read_csv(bars_dir + "rejects.csv")
    fact_rejected_record = pd.concat([m1_rejects] + rejected, ignore_index=True)
    fact_rejected_record["run_id"] = None  # not recorded by the reject helper
    fact_rejected_record = fact_rejected_record[
        ["source_file", "source_row", "reason", "raw_payload", "run_id"]
    ]
    rows += load(engine, fact_rejected_record, "fact_rejected_record")

    return rows


# =====================================================================
# REGIME LABELS (load_warehouse.py step 17, part 2)
# =====================================================================
def load_regime_labels(engine, pack):
    labels = pd.read_csv(pack + "regime_labels.csv")
    labels = labels.rename(columns={"date": "trading_date", "regime": "reference_regime"})
    return load(engine, labels, "regime_labels_reference")
