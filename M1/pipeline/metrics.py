"""M1 4 metrics in pandas, over the curated output in reusable form

Each metric returns its value and the policy behind it

"""
import pandas as pd

import clean_marketsim as cm


def bar_completeness(canonical, calendar, symbols, events, runs):
    """Metric 1: bars present / bars expected, per run, symbol and day"""
    days = calendar.loc[calendar["is_trading_day"] & (calendar["date"] <= cm.WINDOW_END),
                        ["date", "session_minutes"]]
    comp = symbols[["security_id", "listing_date", "delisting_date"]]
    exp = days.merge(comp, how="cross")                                 # every day x every company
    exp = exp[(exp["date"] >= exp["listing_date"])
              & (exp["delisting_date"].isna() | (exp["date"] < exp["delisting_date"]))]
    exp = pd.concat([exp, days.assign(security_id="INDEX")])            
    exp = exp.merge(runs[["run_id"]], how="cross")                      # x every run
    exp["expected"] = exp["session_minutes"].astype("int64")

    for _, halt in events[events["type"] == "halt"].iterrows():         # a halt removes expected minutes
        is_halt = (exp["security_id"] == halt["security_id"]) & (exp["date"] == halt["time_local"].normalize())
        exp.loc[is_halt, "expected"] -= int(halt["details_duration_minutes"])

    acc = canonical.groupby(["run_id", "security_id", "trading_date"]).size().rename("accepted").reset_index()
    result = exp.merge(acc, left_on=["run_id", "security_id", "date"],
                       right_on=["run_id", "security_id", "trading_date"], how="left")
    result["accepted"] = result["accepted"].fillna(0).astype("int64")
    result["completeness"] = result["accepted"] / result["expected"]
    value = result["accepted"].sum() / result["expected"].sum()
    breakdown = result[["run_id", "security_id", "date", "expected", "accepted", "completeness"]]
    return value, breakdown


def ohlc_validity(canonical, rejects, raw_bars):
    """Metric 2: share of bars that reached the OHLC check and passed it"""
    later = rejects.loc[(rejects["source_file"] == "bars_1m.parquet")
                        & rejects["reason"].isin(["INVALID_OHLC", "INVALID_NUMERIC_RANGE",
                                                  "MISSING_REQUIRED_FIELD"]), "source_row"]
    reached = set(canonical["source_row"]) | set(later)        # accepted bars + bars rejected at or after the check
    checked = raw_bars.loc[raw_bars["source_row"].isin(reached), cm.PRICES].dropna()   # raw prices, as delivered
    valid = ((checked["low"] <= checked[["open", "close"]].min(axis=1))
             & (checked["high"] >= checked[["open", "close"]].max(axis=1))
             & (checked > 0).all(axis=1))
    return valid.mean(), int(valid.sum()), len(checked)


def reconciliation_rate(reconciliation):
    """Metric 3: matched days within tolerance / days present in both sources"""
    counts = reconciliation["status"].value_counts()
    both = counts.get("matched", 0) + counts.get("mismatched", 0)
    return counts.get("matched", 0) / both, counts


def rejected_and_late(canonical, rejects, raw_bars):
    """Metric 4: rejected / received and late / accepted"""
    received, accepted = len(raw_bars), len(canonical)
    rejected = int((rejects["source_file"] == "bars_1m.parquet").sum())
    assert accepted + rejected == received, "rows lost: accepted + rejected != received"
    late = int((canonical["lateness_s"] > cm.LATE_AFTER_S).sum())
    return rejected / received, late / accepted, rejected, received, late, accepted


def compute(tables):
    """Return one table: metric, value, numerator, denominator, policy"""
    c, rj, raw = tables["canonical"], tables["rejects"], tables["raw_prices"]
    m1, breakdown = bar_completeness(c, tables["calendar"], tables["symbols"], tables["events"], tables["runs"])
    m2, valid, checked = ohlc_validity(c, rj, raw)
    m3, counts = reconciliation_rate(tables["reconciliation"])
    m4a, m4b, rejected, received, late, accepted = rejected_and_late(c, rj, raw)
    both = counts.get("matched", 0) + counts.get("mismatched", 0)
    rows = [
        ("1 bar_completeness", m1, int(breakdown["accepted"].sum()), int(breakdown["expected"].sum()),
         "accepted canonical bars / expected bars; expected = calendar session minutes on each trading day "
         "2025-01-02..2025-06-30 (early close 04-17 = 210) x each security listed that day (+ INDEX) x each run, "
         "minus the 45-minute GALR halt"),
        ("2 ohlc_validity_rate", m2, valid, checked,
         "bars that reached the OHLC check (accepted + INVALID_OHLC/NUMERIC_RANGE/MISSING_REQUIRED_FIELD rejects), "
         "missing prices excluded; valid = low <= min(open,close), high >= max(open,close), all prices > 0"),
        ("3 minute_to_daily_reconciliation_rate", m3, counts.get("matched", 0), both,
         f"days in both sources whose split-adjusted derived OHLC is within ${cm.RECON_TOLERANCE} of the vendor; "
         f"match rate (in both sources) = {both / len(tables['reconciliation']):.2%}; "
         f"missing in vendor = {counts.get('missing_in_vendor', 0)}, "
         f"missing in minute bars = {counts.get('missing_in_minute_bars', 0)}"),
        ("4a rejected_record_rate", m4a, rejected, received,
         "rejected rows of bars_1m.parquet / all rows received; one enum reason per row, brief's priority order"),
        ("4b late_record_rate", m4b, late, accepted,
         f"accepted bars received more than {cm.LATE_AFTER_S} s after the bar's end (start + 1 min); "
         "late bars are kept, not rejected"),
    ]
    return pd.DataFrame(rows, columns=["metric", "value", "numerator", "denominator", "policy"])


def main():
    tables = cm.run()
    metrics = compute(tables)
    cm.OUT_DIR.mkdir(parents=True, exist_ok=True)
    metrics.to_csv(cm.OUT_DIR / "metrics.csv", index=False)
    print(metrics[["metric", "value", "numerator", "denominator"]].to_string(index=False))


if __name__ == "__main__":
    main()
