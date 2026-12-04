"""M1: clean, metrics, load into PostgreSQL

This is the script the Docker container runs (ENTRYPOINT)
"""
import clean_marketsim
import load_to_postgres
import metrics


def main():
    print("1. clean and integrate")
    tables = clean_marketsim.main() # writes canonical bars, rejects, reconciliation

    print("2. first metrics")
    m = metrics.compute(tables)
    m.to_csv(clean_marketsim.OUT_DIR / "metrics.csv", index=False)
    print(m[["metric", "value", "numerator", "denominator"]].to_string(index=False))
    del tables  # free memory before loading

    print("3. load into PostgreSQL")
    load_to_postgres.main()
    print("pipeline finished")


if __name__ == "__main__":
    main()
