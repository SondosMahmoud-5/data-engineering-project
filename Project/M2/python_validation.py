import pandas as pd
import numpy as np

# Read input files
daily = pd.read_csv("evidence/daily_returns_validation.csv")
sql5 = pd.read_csv("evidence/metric_volatility_sql.csv")
sql7 = pd.read_csv("evidence/metric_index_daily_sql.csv")

# METRIC 5: Python calculations
def metric5(g):
    r = g["daily_log_return"].dropna()
    h, l = g["high"], g["low"]
    valid = (h > 0) & (l > 0)

    return pd.Series({
        "realised_volatility_python": r.std() * np.sqrt(252),
        "parkinson_volatility_python":
            np.sqrt((np.log(h[valid] / l[valid]) ** 2).mean()
                    / (4 * np.log(2)) * 252)
    })

py5 = daily.groupby(["run_id", "security_id"]).apply(
    metric5, include_groups=False
).reset_index()

py5.to_csv("evidence/metric5_python.csv", index=False)

# Compare Metric 5
compare5 = py5.merge(sql5, on=["run_id", "security_id"])
compare5.to_csv("evidence/metric5_comparison.csv", index=False)

# METRIC 7: Python calculations on SEC_INDEX
def metric7(g):
    r = g["daily_log_return"].dropna().to_numpy()
    mean = np.mean(r)
    std = np.std(r)

    return pd.Series({
        "skewness_python": np.mean((r - mean)**3) / std**3,
        "excess_kurtosis_python": np.mean((r - mean)**4) / std**4 - 3
    })

py7 = daily[daily["security_id"] == "SEC_INDEX"].groupby(
    "run_id"
).apply(metric7, include_groups=False).reset_index()

py7.to_csv("evidence/metric7_python.csv", index=False)

# Compare Metric 7
compare7 = py7.merge(sql7, on="run_id")
compare7.to_csv("evidence/metric7_comparison.csv", index=False)

print("Created four CSV files in evidence:")
print("metric5_python.csv")
print("metric5_comparison.csv")
print("metric7_python.csv")
print("metric7_comparison.csv")