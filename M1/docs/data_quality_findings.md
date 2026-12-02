Data-quality findings: 

1) Bars:
File profile: 4,276,175 rows
- Missing close price: 854 rows
   - Detected: `describe()` showed `close` count = 4,275,321 vs 4,276,175 for other columns; confirmed with `isna().sum()`.
   - Decision: rejected as `MISSING_REQUIRED_FIELD`. No close means no return or daily bar can be computed.

- Negative volume: 853 rows
   - Detected: `describe()` showed minimum volume −47,568; counted with `volume < 0`.
   - Decision: rejected as `INVALID_NUMERIC_RANGE`. Shares traded cannot be negative.

- Invalid OHLC: 1,282 rows
   - Detected: row-wise check that `low ≤ open, close ≤ high`.
   - Decision: rejected as `INVALID_OHLC`.

- Duplicate bars: 15,120 rows
   - Detected: `duplicated(["run_id", "ticker", "ts"])` after sorting by `received_at`.
   - Decision: the copy with the earliest `received_at` is kept; later copies rejected as `DUPLICATE_BAR`.

- Unknown simulation run: 260 rows
   - Detected: `value_counts()` on `run_id` showed `RUN-TEST`, which is not in `sim_runs.json`.
   - Decision:* rejected as `UNKNOWN_RUN`.

- Different timestamp conventions per run
   - Detected: `ts` length groups (`str.len().value_counts()`), samples per length, and a crosstab by run.
     - Length 19, `2025-01-02 09:30:00`: exchange local time (canonical).
     - Length 20, `2025-01-02T14:30:00Z`: UTC. Almost all of RUN-2025B (1,424,849 of 1,424,991 rows) is exported this way.
   - Decision: UTC timestamps converted to America/New_York and flagged `TS_CONVERTED_FROM_UTC`.

- Malformed timestamps: 425 rows
   - 151 rows: `2025-02-30 10:00:00`, an impossible date (February 2025 has 28 days).
   - 115 rows: the text `not-a-time`.
   - 159 rows: all carry the identical value `31/03/2025 10:15` (`dd/mm/yyyy HH:MM`). It can be parsed, but it contradicts `received_at`: these bars were received at dates spread from January to June (lateness from −88 days to several days), so the value is a placeholder, not the bar's minute.
   - Detected: parsing with the declared formats, then comparing parsed time against `received_at`.
   - Decision: rejected as `MALFORMED_TIMESTAMP`.

- Unknown Symbol: 144293 rows
   - 144,253 minute-bar records could not be matched to a valid `security_id` using the available `symbols` and `symbols_history` reference data. These records belong to two ticker values: `INDEX` (143,863 records) and `ZZZT` (390 records).
   - Decision: The unmatched records were excluded from the canonical bar dataset and recorded in the rejects table under `UNKNOWN_SYMBOL`, preserving their source lineage.

- Prices not comparable across time (stock split)
   - Detected: JORV's close falls from 386.73 (2025-03-31) to 192.49 (2025-04-01), about half.
   - Decision: see the split finding under events; bars before the split get `adj_factor = 0.5`.


2) symbols.csv:
-I noticed here that the total entries are 31 while the unique values for the security ID are only 30 , so there must be a duplicate value.
-The security ID that was duplicated is SEC009, So let's check if it has the same values in all columns or it is a different entry ?
First we need to make sure that all values have the same Format.
-After checking, The only difference between the two duplicate rows is the _source_row column, which is expected since it is a unique identifier for each row. All other columns have identical values, indicating that these rows are indeed duplicates in terms of their data content.     
-We have also noticed that there is only one entry in the "delisting_date" variable, but we decided to keep it for further investigation with other Datasets.
-The dataset contains 30 securities with complete data for the numeric variables shown. The shares_outstanding variable ranges from 41 million to 891 million shares, with a mean of 425.7 million and a median of 411 million, indicating a relatively balanced distribution. The wide range and high standard deviation suggest substantial variation in company size.
-The distribution of shares_outstanding shows substantial variation across tickers. **TAVV** has the largest number of outstanding shares (891 million), while the smallest number is for **ROSS** ticker with shares (41 million). This wide range suggests that the dataset contains companies of varying sizes, which may influence subsequent analyses involving price, trading volume, or market value.
-The shares_outstanding variable shows substantial variation across securities, ranging from 41 million to 891 million shares. The distribution is relatively balanced around a median of 411 million shares, and no significant outliers are observed based on the boxplot analysis.
-The dataset contains 30 unique securities, each represented by a unique ticker symbol.

3) symbol.history.csv:
-symbol history dataset includes only 3 entries for 3 different companies in which there is a change that happened.
-We matched its format with symbols data set.


4) exchange_calendar.csv
- Finding 1: Booleans and dates are text
    - data-quality issues:
        - is_trading_day was stored as text instead of Boolean values. 
        - date was stored as text instead of datetime values.
    - Both convert cleanly: 
        - no date failed `to_datetime(errors="coerce")`
        - no boolean failed to map
    - Decision: Convert columns explicitly to their appropriate data types and check for conversion failures
- Finding 2: Coverage is complete
    - dataset contains every expected trading-calendar date within the period (129 unique dates from 2025-01-02 to 2025-07-01), without gaps or unexpected dates.
    -  no weekends as stock exchanges don't trade on weekends
    - no missing weekdays
    - one time zone (`America/New_York`), which makes date and time comparisons more reliable
    - Decision: Use it as delivered as it is complete
- Finding 3 Five holidays (US Market Holidays), and their missing session hours are structural
    - The 5 missing `session_open` / `session_close` values are exactly the 5 closed days (missing rate 100% when closed, 0% when open): 01-20, 02-17, 04-18, 05-26, 06-19.
    - These are not lost data. Any bar dated on one of these days should not exist.
    - Decision: 
        - Keep the nulls & don't fill these missing values. 
        - If a price bar appears on one of these five holidays, it should be classified as: `OUTSIDE_SESSION`
- Finding 4: One trading day has early close: 2025-04-17 ends at 13:00
    - 123 trading days in the batch window. 122 have 390 minutes (09:30–16:00); 04-17 has 210 minutes (09:30–13:00).
    - Bars between 13:00 and 16:00 on 04-17 are outside the session, and the expected-bars count for that day is 210, not 390.
    - Decision: Read session length from the calendar per day and do not assume 390
- Finding 5: Daylight saving time starts on 2025-03-09
    - Opening time changes during march: The 09:30 New York open is 14:30 UTC until 03-07 and 13:30 UTC from 03-10.
    - A source that stores UTC shows a one-hour jump in its opening time in March
    - Decision: Convert time zones with a real time-zone library (`tz_localize` / `tz_convert`), not with a fixed offset


5) sim_runs.json
- Finding 1: RUN-2025B is in the file twice
    - 4 objects for 3 runs. The two RUN-2025B objects differ only in `created_at` (07-02 and 07-03), so they share the key `(run_id, config_version)`.
    - The run configuration is a Type-2 dimension keyed on `(run_id, config_version)`. Two rows with the same key would duplicate every RUN-2025B bar on a join.
    - Decision: Keep the latest `created_at` and log the older copy as a re-export
- Finding 2: Unit error: RUN-2025C has `volatility.sigma_annual = 18`
    - Runs A and B have 0.18; C has 18. That is a percentage written where a decimal is expected
    - Any comparison of configured against measured volatility would be wrong by a factor of 100 for run C. this is a labelling error in the config, not in the data
    - Decision: Flag it. do not rescale (non fatal problems are kept and flagged). Certification measures the output, so it does not change any metric.

6) vendor_daily.csv
- Finding 1: Structurally clean
    - 10,831 rows, no nulls, no duplicate keys, all runs and tickers known, every date a trading day (no 01-20 rows), OHLC valid, no negative values
    - The vendor file's problems are about conventions, not broken rows, so they only show when we compare it with the minute bars
    - Decision: Accept all rows
-For the Open,High,low and close Prices we can observe the following: Prices vary greatly across securities the range between the min value and max value is very large, Mean value is greater than the Median, indicating a right-skewed distribution, as there are some High values dragging the distribution to the right.
-The dataset contains 32 unique securities observed across 3 independent simulation runs (RUN-2025A, RUN-2025B, and RUN-2025C) covering the period from January to June 2025.
-We can also observe that, The median of RUN-2025C is higher than the other two runs, with a wider spread contaning more high price outliers.
while RUN-2025A and RUN-2025B look quite similar.
-Based on the above table:
All 32 tickers are present across the 3 simulation runs. However, the number of observations per ticker varies substantially. While most tickers contain approximately 120-123 daily observations per run, some securities such as ORBT and DOVV contain considerably fewer records, suggesting shorter trading histories or missing data periods.
-The dataset exhibits varying ticker lifetimes. While several securities are present throughout the entire observation window (123 trading days), others appear only during part of the period. For example, DOVV is present only from 12-May-2025 to 30-Jun-2025 (34 trading days), whereas ORBT is present only from 02-Jan-2025 to 14-Mar-2025 (50 trading days). This suggests that the dataset includes securities entering and leaving the trading universe over time.
-The analysis reveals considerable variation across securities in both price and trading activity. INDEX is characterized by the highest average closing price and trading volume, whereas the remaining securities exhibit comparatively lower and more clustered values.


7) events.json
File profile: 62 events after flattening 
- Detail columns are type-dependent (not missing data)**
   - Detected: `isna().sum()` and `value_counts()` on `type`: 60 earnings, 1 split, 1 halt. `details_ratio` and `details_duration_minutes` are each empty in 61 rows, and `details_session` in 2.
   - Decision: expected nulls; each detail applies to one event type only. Not treated as missing.

- Split ratio stored as text
   - Detected: `describe()` on `details_ratio` returned text statistics (dtype `object`); value `"2:1"`.
   - Decision: will be used in `adj_factor`.

- Stock split confirmed across three sources
   - `events.json`: 2:1 split for JORV on 2025-04-01.
   - `symbols.csv`: JORV = SEC010.
   - `symbol_history.csv`: SEC010 shares doubled (207M → 414M) on 2025-04-01.
   - `bars_1m.parquet`: JORV's price halves on the same date.
   - Decision: bars of SEC010 before 2025-04-01 get `adj_factor = 0.5`; `adj_close = close × adj_factor`. Raw OHLC unchanged.

- Halt of 45 minutes
   - Detected: `describe()` on halt durations.
   - Decision: valid; subtracted from expected bars on that day for the bar-completeness metric.

- Event using a pre-rename ticker: 1 event
   - Detected: the ticker `ORBT` (EV0023, 2025-03-12) did not match `symbols.csv`, which only lists the current ticker `ORBX`. `symbol_history.csv` shows ORBT → ORBX effective 2025-03-17.
   - Decision: on the event date ORBT was valid, so it was resolved to SEC017. Not rejected.

- Events outside the company's listing period: 3 events**
   - EV0016 (CELK, 2025-02-14): CELK (SEC029) was only listed from 2025-03-03.
   - EV0021 (DOVV, 2025-03-06): DOVV (SEC030) was only listed from 2025-05-12.
   - EV0055 (YARL, 2025-05-30): YARL (SEC025) was delisted on 2025-04-30.
   - Detected: date-related join to symbol periods (listing date → delisting date); no period covers the event date.
   - Decision: rejected as `UNKNOWN_SYMBOL` (ticker matches no company valid on the event's date). Result: 59 linked + 3 rejected = 62.


### Exchange Calendar Merge & Validation

   - Merged `bars_symbol_matched` with `exchange_calendar` using a left join on `trading_date` and `date`, respectively, with `many_to_one` validation.

Session status was assigned as follows:

   - IN_SESSION: `is_trading_day = True`, `trading_date = date`, and `bar_time` falls between `session_open` and `session_close` (opening time inclusive, closing time exclusive).
   - OUTSIDE_SESSION: All other records.
   - The 16,189 OUTSIDE_SESSION records were rejected under `OUTSIDE_SESSION`, leaving 4,098,825 valid in-session bars for subsequent processing.


   
### Vendor Daily vs. Canonical Daily Reconciliation

   - Total number of rows in `Vendor Daily`: 10,831
   - Total number of rows in `Canonical Daily` (after converting minute bars to daily records): 10,557
   1) Verify whether Vendor matches raw prices or adjusted prices:
      - First before the matching, we need to check whether the Vendors values matches the raw values or the adjusted ones after adjusting for the splits.
      - Compare Vendor prices against adjusted Canonical prices
      - Select the columns required for the comparison from both datasets: Vendor contains daily close prices, while Canonical contains the split-adjusted close prices and adjustment factors.
      - Standardize date formats to ensure accurate joins.
      - Using .normalize() removes the time component and keeps only the date.
      - Merge the datasets using run_id, ticker, and trading date to align corresponding observations from Vendor and Canonical.
      - Calculate the absolute difference between Vendor close prices and
      - Canonical adjusted close prices. Smaller differences indicate that Vendor prices are already aligned with the adjusted Canonical prices.
   2) Aggregate minute bars to daily OHLC:
      2.1)  Prepare the Daily Dataset
         - Vendor prices were previously validated as already split-adjusted.
            Therefore, adjusted Canonical prices (adj_open, adj_high, adj_low,and adj_close) will be used to construct comparable daily OHLC data.

         - Minute-level Canonical bars are aggregated into daily OHLC records using:
            - the first adjusted price as the Open
            - the maximum adjusted price as the High
            - the minimum adjusted price as the Low
            - the last adjusted price as the Close

      2.2)  Prepare the Daily Dataset
        - The Vendor daily OHLC dataset is prepared by selecting the required fields (run_id, ticker, date, open, high, low, and close).  
        - Date fields are standardized to ensure both datasets can be joined consistently on run_id, ticker, and trading date during the reconciliation process.
   3) Reconcile by run_id + ticker + date:
         3.1) Match Canonical and Vendor Records:
            - The daily Canonical and Vendor datasets are joined using run_id, ticker, and trading date.
               A full outer join is performed to identify:
               - records present in both datasets (matched)
               - records present only in Canonical (left_only)
               - records present only in Vendor (right_only)
            - The merge is validated as one-to-one to ensure that each run, ticker, and date combination appears only once in each dataset.
         3.2) Calculate OHLC Differences
            - Only records present in both datasets are retained for price reconciliation.
            - the absolute difference for each OHLC is calculated to measure the magnitude of the discrepancy regardless of direction.

         3.3) Review Merge Results:
            - Merge statistics are reviewed to determine the number of matched and unmatched records.
            - A sample of the reconciliation output is displayed to verify that records were joined correctly before proceeding with the detailed analysis of mismatches.
   4) Investigate unmatched rows.
      4.1) Extract Unmatched Records:
            - Identify observations that are present in the Canonical dataset but could not be matched to a Vendor record.
            - Review unmatched observations before proceeding with the price reconciliation analysis.
      4.2) Analyze Unmatched Record Distribution:
            - Analyze the distribution of unmatched records across runs, tickers, and trading dates.
            - Determine whether the unmatched observations indicate a systematic reconciliation issue.
   5) Analyze OHLC Differences for Matched Records:
      5.1) Review the Distribution of OHLC Differences:
         - Calculate summary statistics for the absolute differences between Canonical and Vendor OHLC values.
         - Evaluate the overall quality of the reconciliation across all matched observations
         - Identify whether discrepancies are widespread or limited to a small number of records.
      
      5.2) Investigate Largest OHLC Differences:
         - Reviewed the top 5 observations with the largest absolute differences for each OHLC component.
         - Compared Canonical and Vendor OHLC values for these observations.
         - Assessed whether discrepancies followed a common pattern.
      5.3) Apply a Reconciliation Tolerance and Quantify Mismatches:
         - A reconciliation tolerance of 0.01 is applied to account for minor pricing differences that may arise from rounding or data processing variations.
         - Matched observations are classified as mismatches when the absolute difference of any OHLC component exceeds the tolerance threshold.
         -The low mismatch rate indicates a high degree of consistency between the Vendor and Canonical daily datasets after adjustment and daily aggregation.
      5.4) Analyze Mismatches by OHLC Field
         - The number of mismatches is calculated separately for Open, High, Low, and Close prices.- The Close price produced the largest number of mismatches (61 observations), followed by the High price (38 observations).
         - Comparatively few discrepancies were observed in Open (10 observations) and Low (8 observations) prices.
      5.5) Analyze Mismatches by Ticker and Date:
         - Mismatches were concentrated in a small number of securities rather than being evenly distributed across the dataset.
         - ORBL recorded the highest number of mismatch days (6), followed by INDEX and JORV (5 each).
         - Although ORBL had the most mismatch days, INDEX exhibited the largest discrepancies, with a maximum Close difference of 10.51 and a maximum High difference of 14.52.
         - Detailed review of mismatch records showed that many Open prices reconciled exactly, while larger differences were primarily observed in High and Close values.
      5.6) Root Cause Analysis:
         - The overall mismatch rate was 0.78%, indicating a high level of agreement between the Vendor and Canonical datasets.
         - Mismatches were concentrated within a small number of securities and trading dates rather than being distributed uniformly across the dataset.
         -RUN-2025B exhibited the highest mismatch rate (1.36%) suggesting that reconciliation exceptions were more prevalent within that specific run.
         - Analysis by OHLC field showed that Close (61 mismatches) and High (38 mismatches) accounted for most reconciliation differences, while Open (10 mismatches) and Low (8 mismatches) generally reconciled successfully.
         - Detailed review of the most problematic trading date showed that several securities exhibited large High and Close differences while Open and Low values frequently matched exactly.
         - These findings suggest that the observed discrepancies are more likely related to price construction, adjustment methodology, or end-of-day pricing conventions rather than ticker mapping or date alignment issues.

