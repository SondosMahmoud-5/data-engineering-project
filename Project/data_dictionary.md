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
- Events: no duplicate `event_id`s were found.

5)  Price adjustment
- Source: split events in `events.json`. One split: JORV (SEC010), 2:1, effective 2025-04-01, confirmed by the share doubling in `symbol_history.csv` and the price halving in the bars.
- Rule: `adj_factor` = 0.5 for bars of that security before the split date; `adj_factor = 1` otherwise. Matching is on `security_id`, so a ticker change cannot break it.
- `adj_close = close × adj_factor`. Raw `open/high/low/close` are kept unchanged.


6) Reconciliation
- Daily bars are derived from accepted minute bars per run, security and trading date: first open, max high, min low, last close, summed volume (raw prices).
- Derived daily bars are the source of truth; `vendor_daily.csv` is a second opinion.
- Vendor tickers are resolved to `security_id` by date.
- Match: all four prices within $0.005 and volume exactly equal. Matched, mismatched, and missing-on-either-side counts are reported.
