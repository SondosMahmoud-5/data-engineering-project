import os  # ← NEW
import pandas as pd
import numpy as np
from sqlalchemy import create_engine

# Create the folder for the results (no error if it already exists)          ← NEW
os.makedirs("evidence/task2", exist_ok=True)  # ← NEW

# Read the inputs straight from the warehouse (::float8 = plain Python numbers)
engine = create_engine("postgresql+psycopg2://root:root@localhost:5432/marketsim")

daily = pd.read_sql(
    """
    SELECT run_id, security_id, trading_date,
           high::float8 AS high, low::float8 AS low,
           daily_log_return::float8 AS daily_log_return
    FROM v_daily_returns
    WHERE trading_date <= '2025-06-30'
""",
    engine,
)

sql5 = pd.read_sql(
    """
    SELECT run_id, security_id,
           realised_volatility::float8  AS realised_volatility,
           parkinson_volatility::float8 AS parkinson_volatility
    FROM metric_volatility
""",
    engine,
)

sql7 = pd.read_sql(
    """
    SELECT run_id,
           skewness::float8        AS skewness,
           excess_kurtosis::float8 AS excess_kurtosis
    FROM metric_index_daily
""",
    engine,
)


# METRIC 5: Python calculations
def metric5(g):
    r = g["daily_log_return"].dropna()
    h, l = g["high"], g["low"]
    valid = (h > 0) & (l > 0)

    return pd.Series(
        {
            "realised_volatility_python": r.std() * np.sqrt(252),
            "parkinson_volatility_python": np.sqrt(
                (np.log(h[valid] / l[valid]) ** 2).mean() / (4 * np.log(2)) * 252
            ),
        }
    )


py5 = (
    daily.groupby(["run_id", "security_id"])
    .apply(metric5, include_groups=False)
    .reset_index()
)

py5.to_csv(
    "evidence/task2/metric5_python.csv", index=False
)  # ← CHANGED (was evidence/)

# Compare Metric 5
compare5 = py5.merge(sql5, on=["run_id", "security_id"])
compare5.to_csv(
    "evidence/task2/metric5_comparison.csv", index=False
)  # ← CHANGED (was evidence/)


# METRIC 7: Python calculations on SEC_INDEX
def metric7(g):
    r = g["daily_log_return"].dropna().to_numpy()
    mean = np.mean(r)
    std = np.std(r)

    return pd.Series(
        {
            "skewness_python": np.mean((r - mean) ** 3) / std**3,
            "excess_kurtosis_python": np.mean((r - mean) ** 4) / std**4 - 3,
        }
    )


py7 = (
    daily[daily["security_id"] == "SEC_INDEX"]
    .groupby("run_id")
    .apply(metric7, include_groups=False)
    .reset_index()
)

py7.to_csv(
    "evidence/task2/metric7_python.csv", index=False
)  # ← CHANGED (was evidence/)

# Compare Metric 7
compare7 = py7.merge(sql7, on="run_id")
compare7.to_csv(
    "evidence/task2/metric7_comparison.csv", index=False
)  # ← CHANGED (was evidence/)

print("Created four CSV files in evidence/task2:")  # ← CHANGED (was evidence)
print("metric5_python.csv")
print("metric5_comparison.csv")
print("metric7_python.csv")
print("metric7_comparison.csv")
