"""reusable cleaning module derived from the cleaning notebook

Input :
    - raw files of marketsim-pack-v1
Output:
    - canonical_bars_<run_id>.parquet (the canonical bar table)
    - rejects.csv (every rejected record. one enum reason + source file and row)
    - daily_reconciliation.csv (derived daily bars vs vendor_daily.csv)
"""

import json
import os
from pathlib import Path

import numpy as np
import pandas as pd

# settings
DATA_DIR = Path(os.getenv("DATA_DIR", "data"))
OUT_DIR = Path(os.getenv("OUT_DIR", "../output"))

EXCHANGE_TZ = (
    "America/New_York"  # declared time convention (from exchange_calendar.csv)
)
WINDOW_END = pd.Timestamp(
    "2025-06-30"
)  # last day of the batch window (2025-07-01 is the stream day)
RECON_TOLERANCE = (
    0.01  # USD: a matched day reconciles if every OHLC diff is within this
)
LATE_AFTER_S = 60  # a bar is late if it arrives more than 60 s after its end
PLACEHOLDER_TS = "31/03/2025 10:15"
REQUIRED = [
    "run_id",
    "ticker",
    "ts",
    "open",
    "high",
    "low",
    "close",
    "volume",
    "received_at",
]
PRICES = ["open", "high", "low", "close"]


# 1. read files
def read_bars(path):
    """Parquet: read it and check its schema"""
    df = pd.read_parquet(path)
    missing = set(REQUIRED) - set(df.columns)
    assert not missing, f"bars_1m.parquet is missing columns: {missing}"
    df["source_row"] = range(
        len(df)
    )  # position in the file, kept for the rejects table
    return df


def read_symbols(path):
    """CSV"""
    df = pd.read_csv(
        path,
        dtype={
            "security_id": "string",
            "ticker": "string",
            "company_name": "string",
            "sector": "string",
            "shares_outstanding": "Int64",
        },
        parse_dates=["listing_date", "delisting_date"],
    )
    df.insert(0, "source_row", range(len(df)))
    return df


def read_symbol_history(path):
    df = pd.read_csv(path, dtype="string")
    df["effective_date"] = pd.to_datetime(
        df["effective_date"], format="%Y-%m-%d"
    )  # ISO in the raw file
    df.insert(0, "source_row", range(len(df)))
    return df


def read_calendar(path):
    """Read everything as text, then convert and check every conversion"""
    df = pd.read_csv(path, dtype="string", keep_default_na=False, na_values=[""])
    df.insert(0, "source_row", range(len(df)))
    df["date"] = pd.to_datetime(df["date"], format="%Y-%m-%d", errors="coerce")
    df["is_trading_day"] = (
        df["is_trading_day"].str.strip().str.lower().map({"true": True, "false": False})
    )
    assert df["date"].isna().sum() == 0 and df["is_trading_day"].isna().sum() == 0

    open_t = pd.to_datetime(df["session_open"], format="%H:%M", errors="coerce")
    close_t = pd.to_datetime(df["session_close"], format="%H:%M", errors="coerce")
    df["open_min"] = (open_t.dt.hour * 60 + open_t.dt.minute).astype(
        "Int64"
    )  # 09:30 -> 570
    df["close_min"] = (close_t.dt.hour * 60 + close_t.dt.minute).astype(
        "Int64"
    )  # 16:00 -> 960
    df["session_minutes"] = df["close_min"] - df["open_min"]  # 390, or 210 on 04-17

    # missing session hours must be exactly the closed days. one zone, the declared one
    assert (df["open_min"].isna() == ~df["is_trading_day"]).all()
    assert df["timezone"].nunique() == 1 and df["timezone"].iloc[0] == EXCHANGE_TZ
    return df


def read_runs(path):
    """Nested JSON: flatten it."""
    with open(path, encoding="utf-8") as f:
        df = pd.json_normalize(json.load(f), sep="_")
    df.insert(0, "source_row", range(len(df)))
    df["created_at"] = pd.to_datetime(df["created_at"], utc=True)
    return df


def read_events(path):
    """Nested JSON: flatten the 'events' list"""
    with open(path, encoding="utf-8") as f:
        df = pd.json_normalize(json.load(f)["events"], sep="_")
    df.insert(0, "source_row", range(len(df)))
    df["time_utc"] = pd.to_datetime(df["time"], utc=True)
    df["time_local"] = df["time_utc"].dt.tz_convert(EXCHANGE_TZ).dt.tz_localize(None)
    df["security_ticker"] = df["security_ticker"].str.strip().str.upper()
    return df


def read_vendor(path):
    df = pd.read_csv(
        path,
        dtype={
            "run_id": "string",
            "ticker": "string",
            "open": "float64",
            "high": "float64",
            "low": "float64",
            "close": "float64",
            "volume": "Int64",
        },
        parse_dates=["date"],
    )
    df.insert(0, "source_row", range(len(df)))
    return df


# rejects
def make_rejects(df, mask, reason, source_file, payload_cols):
    """One row per rejected record: one enum reason and a pointer to its source file and row."""
    bad = df.loc[mask]
    payload = (
        bad[payload_cols]
        .astype(str)
        .apply(lambda row: "; ".join(f"{c}={row[c]}" for c in payload_cols), axis=1)
    )
    return pd.DataFrame(
        {
            "source_file": source_file,
            "source_row": bad["source_row"].to_numpy(),
            "reason": reason,
            "raw_payload": payload.to_numpy() if len(bad) else [],
        }
    )


# reference data
def clean_symbols(symbols):
    """SEC009 appears twice (second copy in lower case). Keep the first copy."""
    dup = symbols["security_id"].duplicated(keep="first")
    rejects = make_rejects(
        symbols, dup, "DUPLICATE_BAR", "symbols", ["security_id", "ticker"]
    )
    return symbols.loc[~dup].copy(), rejects


def clean_runs(runs):
    """RUN-2025B is exported twice: keep the latest created_at. Flag RUN-2025C's sigma of 18"""
    runs = runs.sort_values("created_at")
    older = runs.duplicated(subset=["run_id", "config_version"], keep="last")
    rejects = make_rejects(
        runs, older, "SCHEMA_VIOLATION", "sim_runs.json", ["run_id", "created_at"]
    )
    runs = runs.loc[~older].sort_values("run_id").reset_index(drop=True)
    runs["quality_flags_runs"] = np.where(
        runs["parameters_volatility_sigma_annual"] > 1,
        "SIGMA_ANNUAL_LOOKS_LIKE_PERCENT",
        "",
    )
    return runs, rejects


def build_symbol_periods(symbols, history):
    """Type-2 symbol table: one row per company per period, split at each history change.

    A record belongs to the period with  valid_from <= record time < valid_to.
    """
    periods = symbols[["security_id", "ticker", "sector", "shares_outstanding"]].astype(
        "string"
    )
    periods["valid_from"] = symbols["listing_date"]
    periods["valid_to"] = symbols["delisting_date"].fillna(
        pd.Timestamp("2262-01-01")
    )  # still listed

    for _, h in history.sort_values("effective_date").iterrows():
        company = periods["security_id"] == h["security_id"]
        current = company & (
            periods["valid_to"] > h["effective_date"]
        )  # the period the change cuts
        before = periods.loc[current].copy()
        before["valid_to"] = h["effective_date"]  # old values end here
        column = h["change_type"]  # ticker / sector / shares_outstanding
        before[column] = h["old_value"]
        periods.loc[current, "valid_from"] = h[
            "effective_date"
        ]  # new values start here
        periods.loc[current, column] = h["new_value"]
        periods = pd.concat([periods, before], ignore_index=True)

    periods["shares_outstanding"] = pd.to_numeric(periods["shares_outstanding"]).astype(
        "Int64"
    )
    return periods.sort_values(["security_id", "valid_from"]).reset_index(drop=True)


def link_to_periods(records, periods, ticker_col, time_col, id_col):
    """Return {id_col: security_id} for records whose ticker was valid at their time."""
    cand = records[[id_col, ticker_col, time_col]].merge(
        periods[["security_id", "ticker", "valid_from", "valid_to"]],
        left_on=ticker_col,
        right_on="ticker",
        how="inner",
    )
    ok = (cand[time_col] >= cand["valid_from"]) & (cand[time_col] < cand["valid_to"])
    matched = cand.loc[ok, [id_col, "security_id"]]
    assert not matched[id_col].duplicated().any(), "a record matched two symbol periods"
    return matched.set_index(id_col)["security_id"]


def link_events(events, periods):
    """Attach security_id to events by the ticker valid at the event's time (ORBT - SEC017)."""
    sec = link_to_periods(
        events, periods, "security_ticker", "time_local", "source_row"
    )
    events = events.copy()
    events["security_id"] = events["source_row"].map(sec)
    unknown = events[
        "security_id"
    ].isna()  # 3 events outside their company's listing period
    return events.loc[
        ~unknown
    ].copy()  # kept out of the event table (not added to rejects)


# bars
def normalise_timestamps(bars):
    """Each run exports ts its own way. Declare one convention (exchange local time)"""
    ts = bars["ts"].astype("string").str.strip()
    fmt_local = pd.to_datetime(
        ts, format="%Y-%m-%d %H:%M:%S", errors="coerce"
    )  # already local
    fmt_utc = pd.to_datetime(
        ts, format="%Y-%m-%dT%H:%M:%SZ", errors="coerce", utc=True
    )  # UTC to local
    fmt_utc = fmt_utc.dt.tz_convert(EXCHANGE_TZ).dt.tz_localize(None)
    fmt_dmy = pd.to_datetime(ts, format="%d/%m/%Y %H:%M", errors="coerce")

    bars["ts_local"] = fmt_local.fillna(fmt_utc).fillna(
        fmt_dmy
    )  # the first format that worked
    bars["quality_flag_bars"] = ""
    bars.loc[fmt_utc.notna(), "quality_flag_bars"] = "TS_CONVERTED_FROM_UTC"
    bars.loc[fmt_dmy.notna(), "quality_flag_bars"] = "TS_REFORMATTED_DMY"
    return bars


def clean_bars(bars, periods, known_runs, calendar):
    """Reject bad bars, one reason each, in the priority order. Return (clean, rejects)"""
    rejects = []
    payload = [
        "run_id",
        "ticker",
        "ts",
        "open",
        "high",
        "low",
        "close",
        "volume",
        "received_at",
    ]

    def reject(mask, reason):
        nonlocal bars
        rejects.append(make_rejects(bars, mask, reason, "bars_1m.parquet", payload))
        bars = bars.loc[~mask]

    bars = normalise_timestamps(bars)

    # 1. DUPLICATE_BAR: natural key (run_id, ticker, local minute). keep the earliest received_at
    bars = bars.sort_values(["received_at", "source_row"])
    reject(
        bars.duplicated(["run_id", "ticker", "ts_local"], keep="first"), "DUPLICATE_BAR"
    )

    # 2. UNKNOWN_SYMBOL: ticker in neither symbols.csv nor symbol_history.csv (ZZZT). INDEX is the index
    reject(
        ~bars["ticker"].str.upper().isin(set(periods["ticker"]) | {"INDEX"}),
        "UNKNOWN_SYMBOL",
    )

    # 3. UNKNOWN_RUN: run not in sim_runs.json (RUN-TEST)
    reject(~bars["run_id"].isin(known_runs), "UNKNOWN_RUN")

    # 4. MALFORMED_TIMESTAMP: unparseable
    reject(bars["ts_local"].isna(), "MALFORMED_TIMESTAMP")
    reject(
        bars["ts"].astype("string").str.strip() == PLACEHOLDER_TS, "MALFORMED_TIMESTAMP"
    )

    # 5. OUTSIDE_SESSION: not a trading day, or outside that day's session
    bars["trading_date"] = bars["ts_local"].dt.normalize()
    bars["bar_min"] = bars["ts_local"].dt.hour * 60 + bars["ts_local"].dt.minute
    bars = bars.merge(
        calendar[["date", "is_trading_day", "open_min", "close_min"]],
        left_on="trading_date",
        right_on="date",
        how="left",
        validate="many_to_one",
    )
    in_session = (
        bars["is_trading_day"].eq(True)
        & (bars["bar_min"] >= bars["open_min"])
        & (bars["bar_min"] < bars["close_min"])
    )
    reject(~in_session.fillna(False).astype(bool), "OUTSIDE_SESSION")

    # 6. INVALID_OHLC: high must be the highest price, low the lowest
    bad_ohlc = (
        (bars["high"] < bars["low"])
        | (bars["high"] < bars[["open", "close"]].max(axis=1))
        | (bars["low"] > bars[["open", "close"]].min(axis=1))
    )
    reject(bad_ohlc, "INVALID_OHLC")

    # 7. INVALID_NUMERIC_RANGE: prices and volume must be > 0
    reject((bars[PRICES + ["volume"]] <= 0).any(axis=1), "INVALID_NUMERIC_RANGE")

    # 8. MISSING_REQUIRED_FIELD: missing close
    reject(bars["close"].isna(), "MISSING_REQUIRED_FIELD")

    # attach security_id: the symbol period valid at the bar's time (ORBT -> SEC017). INDEX keeps "INDEX"
    sec = link_to_periods(bars, periods, "ticker", "ts_local", "source_row")
    bars = bars.assign(security_id=bars["source_row"].map(sec))
    bars.loc[bars["ticker"] == "INDEX", "security_id"] = "INDEX"
    reject(bars["security_id"].isna(), "UNKNOWN_SYMBOL")

    return bars, pd.concat(rejects, ignore_index=True)


def split_factors(bars, events):
    """adj_factor = 1/ratio for bars of a split security before the split date, 1 otherwise"""
    splits = events.loc[
        events["type"] == "split", ["security_id", "time_local", "details_ratio"]
    ].copy()
    parts = (
        splits["details_ratio"].str.split(":", expand=True).astype(float)
    )  # "2:1" -> 2.0, 1.0
    splits["ratio"] = parts[0] / parts[1]
    splits["split_date"] = splits["time_local"].dt.normalize()

    bars = bars.merge(
        splits[["security_id", "split_date", "ratio"]],
        on="security_id",
        how="left",
        validate="many_to_one",
    )
    bars["adj_factor"] = 1.0
    before = bars["split_date"].notna() & (bars["ts_local"] < bars["split_date"])
    bars.loc[before, "adj_factor"] = 1 / bars.loc[before, "ratio"]
    for col in PRICES:
        bars[f"adj_{col}"] = bars[col] * bars["adj_factor"]
    return bars.drop(columns=["split_date", "ratio"])


def build_canonical(bars, runs):
    """The canonical bar table, 20 columns (Dataset Description, section 5)"""
    # >>> CHANGED (M2): columns now follow the canonical bar model exactly:
    # >>>   - ADDED   open, high, low, close: raw prices "as delivered, after validation"
    # >>>   - REMOVED adj_open, adj_high, adj_low: not in the model (adj_close is kept)
    # >>>   - REORDERED volume and adj_factor to the model's order
    # >>> Before: 19 columns. After: 20 columns.
    bars = bars.merge(
        runs[["run_id", "quality_flags_runs"]],
        on="run_id",
        how="left",
        validate="many_to_one",
    )
    start_utc = bars["ts_local"].dt.tz_localize(EXCHANGE_TZ).dt.tz_convert("UTC")
    end_utc = start_utc + pd.Timedelta(minutes=1)
    flags = (
        bars["quality_flags_runs"].fillna("")
        + "|"
        + bars["quality_flag_bars"].fillna("")
    ).str.strip("|")

    return (
        pd.DataFrame(
            {
                "bar_id": bars["run_id"]
                + "|"
                + bars["security_id"]
                + "|"
                + bars["ts_local"].dt.strftime("%Y-%m-%d %H:%M"),
                "source_file": "bars_1m.parquet",
                "source_row": bars["source_row"],
                "run_id": bars["run_id"],
                "security_id": bars["security_id"],
                "ticker_as_traded": bars["ticker"],
                "bar_start_local": bars["ts_local"],
                "bar_start_utc": start_utc,
                "trading_date": bars["trading_date"],
                "minute_of_session": bars["bar_min"] - 570,  # minutes since 09:30
                # >>> CHANGED (M2): raw OHLCV as delivered, then adj_factor and adj_close
                "open": bars["open"],
                "high": bars["high"],
                "low": bars["low"],
                "close": bars["close"],
                "volume": bars["volume"],
                "adj_factor": bars["adj_factor"],
                "adj_close": bars["adj_close"],
                # <<< end of change
                "received_at_utc": bars["received_at"],
                "lateness_s": (bars["received_at"] - end_utc).dt.total_seconds(),
                "quality_flags": flags,
            }
        )
        .sort_values(["run_id", "security_id", "bar_start_local"])
        .reset_index(drop=True)
    )


# reconciliation
def derive_daily(canonical):
    """Daily bars from the minute bars of the same run, symbol and trading day"""
    # >>> CHANGED (M2): the canonical table no longer stores adj_open/adj_high/adj_low,
    # >>> so rebuild them here with the same rule as split_factors() (price * adj_factor).
    # >>> The daily bars come out exactly as before.
    canonical = canonical.assign(
        adj_open=canonical["open"] * canonical["adj_factor"],
        adj_high=canonical["high"] * canonical["adj_factor"],
        adj_low=canonical["low"] * canonical["adj_factor"],
    )
    # <<< end of change
    return (
        canonical.sort_values("bar_start_local")
        .groupby(
            ["run_id", "security_id", "ticker_as_traded", "trading_date"],
            as_index=False,
        )
        .agg(
            open=("adj_open", "first"),
            high=("adj_high", "max"),
            low=("adj_low", "min"),
            close=("adj_close", "last"),
        )
    )


def reconcile(daily, vendor):
    """Full outer join on (run_id, ticker, date). status = matched / mismatched / missing"""
    rec = daily.merge(
        vendor[["run_id", "ticker", "date"] + PRICES],
        left_on=["run_id", "ticker_as_traded", "trading_date"],
        right_on=["run_id", "ticker", "date"],
        how="outer",
        indicator=True,
        validate="one_to_one",
        suffixes=("_derived", "_vendor"),
    )
    diff_cols = []
    for col in PRICES:
        rec[f"{col}_abs_diff"] = (rec[f"{col}_derived"] - rec[f"{col}_vendor"]).abs()
        diff_cols.append(f"{col}_abs_diff")

    rec["status"] = np.select(
        [
            rec["_merge"] == "left_only",
            rec["_merge"] == "right_only",
            (rec[diff_cols] > RECON_TOLERANCE).any(axis=1),
        ],
        ["missing_in_vendor", "missing_in_minute_bars", "mismatched"],
        default="matched",
    )
    rec["ticker_as_traded"] = rec["ticker_as_traded"].fillna(rec["ticker"])
    rec["trading_date"] = rec["trading_date"].fillna(rec["date"])
    return rec.drop(columns=["ticker", "date", "_merge"])


# the whole stage
def run(data_dir=None):
    """Read, clean and integrate. Returns a dict of every table for later steps"""
    data_dir = Path(data_dir or DATA_DIR)
    calendar = read_calendar(data_dir / "exchange_calendar.csv")
    symbols, sym_rejects = clean_symbols(read_symbols(data_dir / "symbols.csv"))
    periods = build_symbol_periods(
        symbols, read_symbol_history(data_dir / "symbol_history.csv")
    )
    runs, run_rejects = clean_runs(read_runs(data_dir / "sim_runs.json"))
    events = link_events(read_events(data_dir / "events.json"), periods)
    vendor = read_vendor(data_dir / "vendor_daily.csv")
    raw_bars = read_bars(data_dir / "bars_1m.parquet")

    raw_prices = raw_bars[
        ["source_row"] + PRICES
    ].copy()  # kept for metric 2; frees the full raw table
    clean, bar_rejects = clean_bars(raw_bars, periods, set(runs["run_id"]), calendar)
    canonical = build_canonical(split_factors(clean, events), runs)
    reconciliation = reconcile(derive_daily(canonical), vendor)

    rejects = pd.concat([bar_rejects, sym_rejects, run_rejects], ignore_index=True)
    return {
        "calendar": calendar,
        "symbols": symbols,
        "periods": periods,
        "runs": runs,
        "events": events,
        "raw_prices": raw_prices,
        "canonical": canonical,
        "rejects": rejects,
        "reconciliation": reconciliation,
    }


def write_outputs(tables, out_dir=None):
    out_dir = Path(out_dir or OUT_DIR)
    out_dir.mkdir(parents=True, exist_ok=True)
    canonical = tables["canonical"]
    for run_id, part in canonical.groupby(
        "run_id"
    ):  # one file per run keeps each file small for Git
        part.to_parquet(
            out_dir / f"canonical_bars_{run_id}.parquet",
            index=False,
            compression="zstd",
        )
    tables["rejects"].to_csv(out_dir / "rejects.csv", index=False)
    tables["reconciliation"].to_csv(out_dir / "daily_reconciliation.csv", index=False)


def main():
    tables = run()
    write_outputs(tables)
    raw, canonical, rejects = (
        tables["raw_prices"],
        tables["canonical"],
        tables["rejects"],
    )
    print(f"read {len(raw):,} bars from {DATA_DIR / 'bars_1m.parquet'}")
    print(f"canonical bars: {len(canonical):,}")
    print("rejects by file and reason:")
    print(rejects.groupby(["source_file", "reason"]).size().to_string())
    print("daily reconciliation:")
    print(tables["reconciliation"]["status"].value_counts().to_string())
    print(f"wrote outputs to {OUT_DIR}")
    return tables


if __name__ == "__main__":
    main()
