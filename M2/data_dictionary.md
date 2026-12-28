#==============================
#Milestone1
#==============================


1) Null policy
- A bar missing any required field (`run_id`, `ticker`, `ts`, `open`, `high`, `low`, `close`, `volume`, `received_at`) is rejected as `MISSING_REQUIRED_FIELD`.
- In events, `details_session`, `details_ratio` and `details_duration_minutes` are type-dependent: each is filled only for its own event type. These nulls are expected and not treated as missing.
- `delisting_date` null means the company is still listed (open-ended validity).

2) Time convention
- The exchange's time zone, America/New_York (from `exchange_calendar.csv`).
- Bar label: a bar is labelled with the start of its minute and ends one minute later.
- formats:
  - `YYYY-MM-DD HH:MM:SS` (local): used as is.
  - `YYYY-MM-DDTHH:MM:SSZ` (UTC): converted to local time.
- Rejected as `MALFORMED_TIMESTAMP`: values that cannot be parsed (`not-a-time`), impossible dates (`2025-02-30 10:00:00`), and the placeholder `31/03/2025 10:15`, which contradicts `received_at` for all 159 rows.
- Events: times carry explicit offsets, are read as UTC first, then converted to local time.

3) Symbol resolution
- Records name companies by ticker, which is only meaningful at a point in time. The stable key is `security_id`.
- A symbol-period table is built from `symbols.csv` + `symbol_history.csv`: one row per company per period, valid from `listing_date` until `delisting_date`, split at each history change.
  - SEC017: ticker `ORBT` until 2025-03-17, `ORBX` from 2025-03-17.
  - SEC022: sector Energy until 2025-05-01, Technology from 2025-05-01.
  - SEC010: 207,000,000 shares until 2025-04-01, 414,000,000 from 2025-04-01.
- A record is linked to the period whose `valid_from ≤ record time < valid_to`.
- Records whose date falls in no valid period are rejected as `UNKNOWN_SYMBOL` (ticker matches no company valid on that date). Example: 3 events outside their company's listing period.

4) Deduplication

- Natural key: (`run_id`, `ticker`, minute), using the converted local minute so bars written in different formats are compared correctly.
- When a key appears more than once, the copy with the earliest `received_at` is kept; the others are rejected as `DUPLICATE_BAR`.
- Runs: `sim_runs.json` exports RUN-2025B twice with the same `(run_id, config_version)`; the latest `created_at` is kept, the older copy is rejected as `SCHEMA_VIOLATION`.
- Events: no duplicate `event_id`s were found.

5)  Price adjustment
- Source: split events in `events.json`. One split: JORV (SEC010), 2:1, effective 2025-04-01, confirmed by the share doubling in `symbol_history.csv` and the price halving in the bars.
- Rule: `adj_factor` = 0.5 for bars of that security before the split date; `adj_factor = 1` otherwise. Matching is on `security_id`, so a ticker change cannot break it.
- `adj_close = close × adj_factor`. Raw `open/high/low/close` are kept unchanged.


6) Reconciliation:
    1) Verify whether Vendor matches raw prices or adjusted prices:
        -  Vendor prices are already split-adjusted and closely match Canonical adj_close.
        - No further price adjustment is required on the Vendor dataset.
    2) Aggregate minute bars to daily OHLC:
        - The validation step showed that Vendor prices are already split-adjusted, so Canonical data must also be compared on an adjusted basis.
        - Sort records chronologically before aggregation.
        - Use the first, max, min, and last adjusted prices as the daily Open, High, Low, and Close, respectively.
        - Group by run_id, security_id, ticker, and trading date to create one daily OHLC record per security.
        - Standardize date formats in both datasets.
    3) Reconcile Daily OHLC Data:
        - 10,831 observations were successfully matched between the Canonical and Vendor datasets.
        - 95 observations were present only in the Canonical dataset.
        - No Vendor-only observations were identified.
        - Approximately 99.1% of observations were successfully matched and are available for reconciliation.

    4) Investigate unmatched rows.
        - Reviewed records classified as left_only during the reconciliation process.
        - Assessed unmatched records by run_id, ticker, and trading_date.
        - Confirmed that unmatched records were distributed across:
            all three runs,
           multiple tickers,
            and multiple trading dates.
        - Found no evidence of a run-specific, ticker-specific, or date-specific reconciliation issue.
      Concluded that the unmatched records most likely reflect isolated coverage differences between the Canonical and Vendor datasets rather than a systematic data quality problem.
    5) Analyze OHLC Differences for Matched Records:
      5.1) Review the Distribution of OHLC Differences:
        - The reconciliation demonstrates a very high level of agreement between Canonical and Vendor datasets.
        - Most observations match exactly.
        - The observed discrepancies appear to be limited to a small number of records rather than representing a systematic pricing issue.
        - Further investigation is required to identify the observations responsible for the largest High and Close differences.
      5.2) Investigate Largest OHLC Differences:
        - The largest discrepancies were concentrated in a small number of securities and trading dates.
        - Most observations continued to reconcile within the selected tolerance despite the presence of several material outliers.
        - The largest differences were primarily observed in High and Close prices, suggesting that reconciliation exceptions were not uniformly distributed across OHLC components.
      5.3) Apply a Reconciliation Tolerance and Quantify Mismatches:
        - A tolerance of $0.01 was applied to identify material pricing differences.
        - Only 0.78% of matched observations exceeded the reconciliation tolerance.
        - The remaining 99.22% of matched observations reconciled successfully within the defined threshold.
      5.4) Analyze Mismatches by OHLC Field:
        - Close prices accounted for the largest number of mismatches, followed by High prices.
        - Open and Low prices exhibited substantially fewer discrepancies.
        - The results indicate that reconciliation exceptions are concentrated primarily in High and Close values.
      5.5) Analyze Mismatches by Ticker and Date:
        - Mismatches were concentrated within a small number of securities rather than being evenly distributed across the dataset.
        - These findings indicate that a limited number of securities account for a disproportionate share of reconciliation exceptions.
      5.6) Root Cause Analysis:
        - Mismatch rates remained low across all runs, ranging from 0.47% to 1.36%.
        - RUN-2025B exhibited the highest mismatch rate.
        - Analysis of the most problematic trading date showed that discrepancies were primarily concentrated in High and Close prices.
        - The results suggest that the observed differences are more likely attributable to pricing methodology or daily bar construction differences rather than systematic mapping or date alignment issues.


7) Metric policies
Population for all four metrics: the runs RUN-2025A, RUN-2025B and RUN-2025C. Time window: 2025-01-02 to 2025-06-30; 2025-07-01 is in the calendar but outside the simulation window, so it is excluded.

1. Bar completeness: 99.90% (4,240,403 / 4,244,805)
    - Completeness = canonical bars / expected bars, where expected = session minutes on each trading day in the window (early close and halt adjusted) × each listed security (+ INDEX) × each run.
    - Expected is built from reference data only (calendar, symbols.csv, sim_runs), not from the canonical table, so a missing day, security or run shows up as 0%, not as no row.
    - Null policy: bars rejected during cleaning, and bars the feed never sent, both count as missing.

2. OHLC validity rate: 99.97% (4,241,249 valid / 4,242,521 checked)
    - Population: bars that reached the OHLC check, i.e. that passed the duplicate, symbol, run, timestamp and session checks (accepted bars plus bars rejected as `INVALID_OHLC`, `INVALID_NUMERIC_RANGE` or `MISSING_REQUIRED_FIELD`).
    - Valid = low ≤ min(open, close), high ≥ max(open, close), and all four prices > 0. Volume is not part of this metric.
    - Null policy: bars with any missing price are excluded.

3. Minute-to-daily reconciliation rate: 99.22% (10,747 / 10,831); match rate 99.13% (10,831 / 10,926)
    - A record is matched when Canonical and Vendor daily observations share the same run_id, ticker and trading_date.
    - A matched observation is reconciled when the absolute differences between Canonical and Vendor Open, High, Low and Close prices are all within the tolerance of $0.01.
    - Null policy: records present in only one dataset (95 Canonical-only, 0 Vendor-only) cannot be compared; they count against the match rate, not the reconciliation rate.

4. Rejected-record rate: 0.84% (35,772 / 4,276,175) and late-record rate: 0.50% (21,199 / 4,240,403)
    - Rejected rate uses every row in bars_1m.parquet. Each rejected row has exactly one reason, assigned in the brief's priority order, and accepted + rejected = received.
    - Late rate uses accepted bars only. A bar is late when it arrives more than 60 s after its end (bar start + 1 minute). Late bars are kept in the batch, not rejected.


#==============================
#Milestone2
#==============================
## Warehouse: loading decisions
- **sim_runs.json:** RUN-2025B appears twice with the same parameters. We keep the latest `created_at` (3 runs).
- **symbols.csv:** SEC009 appears twice (ISTK and istk). We keep the uppercase-ticker row (30 companies).
- **The index** is stored in `dim_symbol` as `SEC_INDEX` with `is_index = TRUE` (M1 called it `INDEX`).
- **Vendor and event rows with an unknown ticker** are now stored in `fact_rejected_record`
  as UNKNOWN_SYMBOL (M1 dropped 3 such events without recording them).


## Data Quality metric comparison VS Milestone 1
| Metric | Warehouse (SQL) | Milestone 1 | Same? |
|---|---|---|---|
| 1 bar_completeness | 4,240,403 / 4,244,805 | 4,240,403 / 4,244,805 |  matched
| 2 ohlc_validity_rate | 4,241,249 / 4,242,521 | 4,241,249 / 4,242,521 | matched
| 3 minute_to_daily_reconciliation_rate | 10,756 / 10,831 | 10,747 / 10,831 | Issue found (explained below) |
| 4a rejected_record_rate | 35,772 / 4,276,175 | 35,772 / 4,276,175 | matched
| 4b late_record_rate | 21,199 / 4,240,403 | 21,199 / 4,240,403 | matched

**Why metric 3 differs (9 days):** 
Some days are exactly 1 cent away from the vendor.
The rule says 1 cent or less counts as matched. SQL does this math exactly, so it
counts them as matched. Python makes tiny rounding errors, so it counted 9 of them
as mismatched. That is the only difference.

## Warehouse tables
Created by `warehouse/schema.sql` and the files in `sql/`. Every load empties and refills the table in one transaction, so two DAG runs give the same rows.

1) Dimensions
- `dim_run`: one row per run, key run_id. Run settings from sim_runs.json as columns (sigma_annual, news_alpha/beta/gamma, intraday boosts, ...).
- `dim_symbol`: one row per security plus the index (SEC_INDEX, is_index = true), key security_id. Ticker, name, sector, listing dates, shares.
- `symbol_history`: one row per change, key (security_id, change_type, effective_date). Old and new value.
- `dim_date`: one row per weekday, key date. Trading day, session hours, session_minutes, early close.
- `dim_time`: one row per session minute, key minute_of_session. Clock time and band (open, midday, close, other).

2) Facts
- `fact_bar_1m`: one row per accepted bar, key bar_id (run + security + local minute). Raw OHLC, volume, adj_factor, adj_close, lateness, source_file, source_row.
- `fact_bar_daily`: one row per run, security and day, key (run_id, security_id, trading_date). Daily OHLC, adj_close, volume, built from fact_bar_1m.
- `fact_vendor_daily`: one row per vendor line, key (source_file, source_row). Run, security, vendor ticker, date, OHLC, volume.
- `fact_event`: one row per event, key event_id. Type, security, time, split ratio, halt minutes.
- `fact_rejected_record`: one row per rejected record, key (source_file, source_row). Reason and raw_payload.

3) Metric tables (key in brackets)
- `data_quality_metrics` (run_id, metric): metrics 1 to 4, plus an ALL row.
- `metric_volatility` (run_id, security_id): metrics 5 and 6.
- `metric_index_daily` (run_id): metrics 7, 8 and 9.
- `metric_intraday` (run_id, minute_of_session): metric 10.
- `regime_daily` (run_id, trading_date): our regime for each day.
- `metric_correlation_regime` (run_id, regime): metric 11.
- `regime_labels_reference` and `metric_regime_detection` (run_id, ...): the labels and metric 12.
- `run_certification` (run_id, stylized_fact): the scorecard.
- `scorecard_log`: when the scorecard was last rebuilt.

4) Denormalisation: ticker_as_traded stays on the facts (tickers change), adj_close sits next to the raw prices, and the run settings are columns of dim_run.

## Metric policies
- Runs A, B and C; trading days 2 January to 30 June 2025.
- Daily return = ln(adj_close / previous day's adj_close) per run and security_id; none on the first day.
- A value that cannot be computed is NULL, and a NULL fails its fact.

1) Completeness: accepted / expected bars (session minutes minus halts, listed securities and the index).
2) OHLC validity: valid / checked bars; bars with a missing price are left out.
3) Reconciliation: days within $0.01 of the vendor on every adjusted OHLC / days in both sources.
4) Rejected rate: rejected / received bars. Late rate: bars more than 60 s late / accepted bars.
5) Realised volatility: STDDEV_SAMP(daily return) × √252.
6) Parkinson volatility: √(AVG(ln(high/low)²) / (4 ln 2)) × √252.
7) Skew and excess kurtosis of the index's daily returns (population moments).
8) Volatility memory: CORR of the index's absolute return with itself 1, 5 and 20 days earlier.
9) Leverage: CORR of the index's return with the next day's absolute return.
10) Intraday shape: mean absolute minute return of the index in the first 30 and last 30 minutes, each / 12:00 to 13:29.
11) Correlation by regime: mean CORR over pairs of stocks with at least 5 common days.
12) Regime detection: precision, recall, F1 and accuracy against regime_labels.csv.

## Regime rule
The index's 20-day trailing volatility (STDDEV_SAMP × √252, at least 10 returns), split per run with NTILE(3): calm, normal, stressed. The labels are never read by the rule, only by metric 12.

## Certification thresholds
A run is certified when all five pass.
1) Volatility memory: lag 1 ≥ 0.10 and lag 5 > 0
2) Excess kurtosis ≥ 2.0
3) Leverage effect ≤ −0.07
4) Intraday shape: both ratios ≥ 1.05
5) Correlation by regime: stressed minus calm ≥ 0.05