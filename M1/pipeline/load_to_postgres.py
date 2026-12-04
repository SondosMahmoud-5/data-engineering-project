"""Load curated M1 tables from OUT_DIR into PostgreSQL
"""
import os
import sys
import time
from pathlib import Path

import pandas as pd
from sqlalchemy import create_engine, text

USER = os.getenv("DB_USER", "root")
PASSWORD = os.getenv("DB_PASSWORD", "root")
HOST = os.getenv("DB_HOST")
PORT = os.getenv("DB_PORT", "5432")
DATABASE = os.getenv("DB_NAME", "marketsim")
OUT_DIR = Path(os.getenv("OUT_DIR", "../output"))


def connect(url, attempts=5, wait=3):
    """Return an engine once the database answers. retry a few times, then give up."""
    engine = create_engine(url)
    for attempt in range(1, attempts + 1):
        try:
            with engine.connect() as conn:
                conn.execute(text("SELECT 1"))
            return engine
        except Exception as e:
            print(f"attempt {attempt}/{attempts} failed:", type(e).__name__, str(e).splitlines()[0])
            if attempt < attempts:
                time.sleep(wait)
    sys.exit(1)


def read_outputs(out_dir):
    """The files written by clean_marketsim.py and metrics.py."""
    canonical = pd.concat([pd.read_parquet(p) for p in sorted(out_dir.glob("canonical_bars_*.parquet"))],
                          ignore_index=True)
    return {
        "canonical_bars": canonical,
        "rejects": pd.read_csv(out_dir / "rejects.csv"),
        "daily_reconciliation": pd.read_csv(out_dir / "daily_reconciliation.csv"),
        "m1_metrics": pd.read_csv(out_dir / "metrics.csv"),
    }


def main():
    if HOST is None:
        print("DB_HOST is not set")
        sys.exit(1)
    url = f"postgresql+psycopg2://{USER}:{PASSWORD}@{HOST}:{PORT}/{DATABASE}"
    print(f"connecting to {HOST}:{PORT}/{DATABASE} as {USER} ...")
    engine = connect(url)
    print("connected successfully")

    for table, df in read_outputs(OUT_DIR).items():
        print(f"loading {table} ({len(df):,} rows) ...")
        df.to_sql(table, engine, if_exists="replace", index=False, chunksize=100_000)
        with engine.connect() as conn:
            n = conn.execute(text(f"SELECT COUNT(*) FROM {table}")).scalar()
        print(f"data ingestion completed: {n:,} rows in table {table}")


if __name__ == "__main__":
    main()
