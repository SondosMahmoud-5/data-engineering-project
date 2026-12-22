"""Milestone 2 Task 3: the certification DAG.

Rebuilds everything from the raw pack:
check the inputs, clean the bars, load the dimensions and the facts, stop on bad data, build the daily
bars, compute the metric tables in parallel, write the scorecard and a report.


"""

from datetime import datetime, timedelta

from airflow.sdk import dag, task


# ---------- settings: paths are the container's----------
PACK = "/opt/airflow/pack/"  # the raw pack
SQL = "/opt/airflow/sql/"  # SQL files, one per table
SCHEMA = "/opt/airflow/warehouse/schema.sql"  # CREATE TABLE IF NOT EXISTS for every table
DATA = "/opt/airflow/data"  # hand-over files between tasks, and the run reports
WAREHOUSE_DB = "postgresql+psycopg2://root:root@db:5432/marketsim"  # "db": the warehouse service

# the files of the pack, and the columns each CSV must have
INPUTS = {
    "bars_1m.parquet": None,  # its columns are checked by clean_marketsim.read_bars
    "sim_runs.json": None,
    "events.json": None,
    "symbols.csv": [
        "security_id",
        "ticker",
        "company_name",
        "sector",
        "listing_date",
        "delisting_date",
        "shares_outstanding",
    ],
    "symbol_history.csv": [
        "security_id",
        "change_type",
        "old_value",
        "new_value",
        "effective_date",
    ],
    "exchange_calendar.csv": [
        "date",
        "is_trading_day",
        "session_open",
        "session_close",
        "timezone",
        "note",
    ],
    "vendor_daily.csv": [
        "run_id",
        "date",
        "ticker",
        "open",
        "high",
        "low",
        "close",
        "volume",
    ],
    "regime_labels.csv": ["run_id", "date", "regime"],
}

# the closed rejection enum 
REASONS = [
    "DUPLICATE_BAR",
    "UNKNOWN_SYMBOL",
    "UNKNOWN_RUN",
    "MALFORMED_TIMESTAMP",
    "OUTSIDE_SESSION",
    "INVALID_OHLC",
    "INVALID_NUMERIC_RANGE",
    "MISSING_REQUIRED_FIELD",
    "LATE_BEYOND_WATERMARK",
    "UNPARSEABLE_RECORD",
    "SCHEMA_VIOLATION",
]

# quality gate: each query counts the BAD rows, so every check must return 0
GATE_CHECKS = {
    "no duplicate bar_id": """
        SELECT COUNT(*) - COUNT(DISTINCT bar_id) FROM fact_bar_1m""",
    "every bar finds its run, security, trading day and minute": """
        SELECT COUNT(*)
        FROM fact_bar_1m f
        LEFT JOIN dim_run    r ON r.run_id = f.run_id
        LEFT JOIN dim_symbol s ON s.security_id = f.security_id
        LEFT JOIN dim_date   d ON d.date = f.trading_date
        LEFT JOIN dim_time   t ON t.minute_of_session = f.minute_of_session
        WHERE r.run_id IS NULL OR s.security_id IS NULL
           OR d.date IS NULL OR d.is_trading_day = FALSE
           OR t.minute_of_session IS NULL""",
    "every rejected record has one reason from the closed enum": """
        SELECT COUNT(*) FROM fact_rejected_record
        WHERE reason IS NULL OR reason NOT IN ({reasons})""",
    "every bar has valid OHLC and volume": """
        SELECT COUNT(*) FROM fact_bar_1m
        WHERE low <= 0 OR low > open OR low > close
           OR high < open OR high < close OR volume < 0""",
}


@dag(
    dag_id="marketsim_certification",
    schedule="0 6 * * 1",  # every Monday at 06:00 UTC (the reason is in the README)
    start_date=datetime(2026, 1, 1),
    catchup=False,
    max_active_runs=1,  # two runs at once would empty each other's tables
    default_args={
        "owner": "marketsim_team",
        "retries": 1,
        "retry_delay": timedelta(seconds=30),
    },
    tags=["marketsim", "milestone2", "certification"],
)
def marketsim_certification():
    @task
    def check_inputs() -> int:
        """Stop the run before the warehouse is touched if a file or a column is missing."""
        import os

        import pandas as pd

        problems = []
        for name, columns in INPUTS.items():
            path = PACK + name
            if not os.path.exists(path):
                problems.append(f"{name}: file not found")
            elif columns is not None:
                header = pd.read_csv(path, nrows=0).columns  # the header only
                for col in columns:
                    if col not in header:
                        problems.append(f"{name}: column '{col}' not found")
        if problems:
            raise ValueError("bad input pack: " + "; ".join(problems))
        print(f"all {len(INPUTS)} input files found, with their columns")
        return len(INPUTS)

    @task(multiple_outputs=True)  # each key of the dict becomes its own XCom
    def clean_bars() -> dict:
        """Run the Milestone 1 module on the raw pack; write Parquet; return the path and counts."""
        from marketsim import clean_marketsim as cm

        tables = cm.run(PACK)
        out = f"{DATA}/m1_output/"
        cm.write_outputs(tables, out)  # canonical_bars_<run>.parquet, rejects.csv, ...

        rejects = tables["rejects"]
        received = len(tables["raw_prices"])  # rows read from bars_1m.parquet
        accepted = len(tables["canonical"])
        bar_rejects = int((rejects["source_file"] == "bars_1m.parquet").sum())
        print(f"received {received}, accepted {accepted}, rejected {bar_rejects} bars")
        return {
            "bars_dir": out,  # the PATH goes through XCom, not the data
            "received": int(received),  # plain int: an XCom is stored as JSON
            "accepted": int(accepted),
            "bar_rejects": bar_rejects,
        }

    @task
    def load_dimensions() -> int:
        """Create any missing table, then reload dim_run, dim_symbol, symbol_history, dim_date, dim_time."""
        from sqlalchemy import create_engine

        from marketsim import warehouse_steps as ws

        engine = create_engine(WAREHOUSE_DB)
        ws.run_sql_file(engine, SCHEMA)  # CREATE TABLE IF NOT EXISTS: safe on every run
        return ws.load_dimensions(engine, PACK)

    @task
    def load_facts(bars_dir: str) -> int:
        """Reload fact_bar_1m, fact_vendor_daily, fact_event and fact_rejected_record."""
        from sqlalchemy import create_engine

        from marketsim import warehouse_steps as ws

        engine = create_engine(WAREHOUSE_DB)
        return ws.load_facts(engine, PACK, bars_dir)

    @task
    def quality_gate(received: int, accepted: int, bar_rejects: int) -> int:
        """Fail the run on bad data, before any metric is computed."""
        from sqlalchemy import create_engine

        from marketsim import warehouse_steps as ws

        engine = create_engine(WAREHOUSE_DB)
        failed = []

        # check 1: accepted plus rejected equals received
        loaded = ws.count(engine, "SELECT COUNT(*) FROM fact_bar_1m")
        loaded_rejects = ws.count(
            engine,
            "SELECT COUNT(*) FROM fact_rejected_record WHERE source_file = 'bars_1m.parquet'",
        )
        print(f"accepted + rejected = received: {loaded} + {loaded_rejects} = {received}?")
        if loaded != accepted or loaded + loaded_rejects != received:
            failed.append(
                f"accepted + rejected = received: {loaded} + {loaded_rejects} != {received}"
            )

        # checks 2 to 5: each query counts the bad rows
        reasons = ", ".join(f"'{r}'" for r in REASONS)
        for name, sql in GATE_CHECKS.items():
            bad = ws.count(engine, sql.format(reasons=reasons))
            print(f"{name}: {bad} bad rows")
            if bad != 0:
                failed.append(f"{name}: {bad} bad rows")

        if failed:
            raise ValueError("quality gate failed: " + "; ".join(failed))
        print("quality gate passed: 5 checks")
        return 5

    @task
    def build_daily() -> str:
        """fact_bar_daily from fact_bar_1m (stops on a volume mismatch), then the daily-returns view."""
        from sqlalchemy import create_engine

        from marketsim import warehouse_steps as ws

        engine = create_engine(WAREHOUSE_DB)
        ws.run_sql_file(engine, SQL + "build_daily.sql")
        ws.run_sql_file(engine, SQL + "v_daily_returns.sql")
        return "fact_bar_daily"

    @task
    def run_sql(files: list) -> str:
        """Run one or more SQL files, in order: one metric table each."""
        from sqlalchemy import create_engine

        from marketsim import warehouse_steps as ws

        engine = create_engine(WAREHOUSE_DB)
        for name in files:
            ws.run_sql_file(engine, SQL + name)
        return files[-1]

    @task
    def regime_detection() -> str:
        """Metric 12: load the labels and score the regime rule against them, once, last."""
        from sqlalchemy import create_engine

        from marketsim import warehouse_steps as ws

        engine = create_engine(WAREHOUSE_DB)
        ws.run_sql_file(engine, SQL + "regime_labels_reference.sql")  # the table
        ws.load_regime_labels(engine, PACK)  # its rows
        ws.run_sql_file(engine, SQL + "metric_regime_detection.sql")
        return "metric_regime_detection"

    @task
    def scorecard() -> int:
        """Rebuild run_certification and record when it was built."""
        from sqlalchemy import create_engine, text

        from marketsim import warehouse_steps as ws

        engine = create_engine(WAREHOUSE_DB)
        ws.run_sql_file(engine, SQL + "run_certification.sql")
        with engine.begin() as conn:
            conn.execute(
                text(
                    """CREATE TABLE IF NOT EXISTS scorecard_log (
                           built_at  TIMESTAMPTZ NOT NULL DEFAULT NOW(),
                           n_rows    INTEGER     NOT NULL)"""
                )
            )
            conn.execute(
                text("INSERT INTO scorecard_log (n_rows) SELECT COUNT(*) FROM run_certification")
            )
        n = ws.count(engine, "SELECT COUNT(*) FROM run_certification")
        print(f"run_certification: {n} rows")
        return n

    @task
    def report(n_rows: int) -> str:
        """Save the run-twice query (rows and checksum per table) and print the scorecard."""
        import os

        import pandas as pd
        from sqlalchemy import create_engine, text

        engine = create_engine(WAREHOUSE_DB)
        with open(SQL + "run_twice_check.sql") as f:
            counts = pd.read_sql(text(f.read()), engine)
        os.makedirs(f"{DATA}/reports", exist_ok=True)
        path = f"{DATA}/reports/run_twice_{datetime.now():%Y%m%d_%H%M%S}.csv"
        counts.to_csv(path, index=False)
        print(counts.to_string(index=False))

        card = pd.read_sql(
            text(
                """SELECT run_id, certified,
                          STRING_AGG(CASE WHEN NOT passed THEN stylized_fact END, ', ') AS failed_facts
                   FROM run_certification
                   GROUP BY run_id, certified
                   ORDER BY run_id"""
            ),
            engine,
        )
        print(f"scorecard ({n_rows} rows):")
        print(card.to_string(index=False))
        print(f"run-twice counts written to {path}")
        return path

    # ---------- the order ----------
    inputs = check_inputs()
    bars = clean_bars()
    dims = load_dimensions()
    facts = load_facts(bars["bars_dir"])
    gate = quality_gate(bars["received"], bars["accepted"], bars["bar_rejects"])
    daily = build_daily()

    # the metric tasks: one function, several tasks (.override gives each its own id)
    volatility = run_sql.override(task_id="volatility")(["metric_volatility.sql"])
    index_daily = run_sql.override(task_id="index_daily")(["metric_index_daily.sql"])
    intraday = run_sql.override(task_id="intraday")(["metric_intraday.sql"])
    quality = run_sql.override(task_id="data_quality")(["data_quality_metrics.sql"])
    regimes = run_sql.override(task_id="regimes_correlation")(
        ["regime_daily.sql", "metric_correlation_regime.sql"]
    )
    detection = regime_detection()
    card = scorecard()

    inputs >> bars >> dims >> facts >> gate >> daily  # a chain
    daily >> [volatility, index_daily, intraday, quality, regimes]  # fan-out
    regimes >> detection  # metric 12 needs regime_daily
    [volatility, index_daily, intraday, quality, detection] >> card  # fan-in
    report(card)


marketsim_certification()  # registers the DAG
