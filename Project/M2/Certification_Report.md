# Task 2 – Certification Report

## 1. Certification Summary

| Run ID | Passed Tests | Total Tests | Certified |
|---|---:|---:|---|
| RUN-2025A | 5 | 5 | YES |
| RUN-2025B | 0 | 5 | NO |
| RUN-2025C | 2 | 5 | NO |

## 2. Run Analysis

### RUN-2025A – Certified
All five certification checks passed. The run satisfies the defined analytical thresholds.

### RUN-2025B – Not Certified
The run fails the certification thresholds despite showing relatively high excess kurtosis and positive correlation by regime.

The main weaknesses are:
- Leverage effect does not reach the required negative threshold.
- Intraday opening and closing ratios do not both reach 1.05.

### RUN-2025C – Not Certified
Only two of the five certification checks pass.

The main weaknesses are:
- Correlation by regime does not meet the minimum stressed-versus-calm difference.
- Excess kurtosis is below the required threshold.
- Leverage effect does not meet the required negative threshold.

## 3. Conclusion

RUN-2025A is the only certified simulation run.

RUN-2025B and RUN-2025C fail certification because their observed analytical behaviour does not satisfy all required certification thresholds.

The results demonstrate that certification evaluates the combined behaviour of volatility, distribution characteristics, intraday patterns, leverage and regime-dependent correlation rather than relying on a single metric.

## 4. Evidence

The detailed certification results are available in:

- `evidence/run_certification.csv`
- `evidence/metric_regime_detection.csv`

The PostgreSQL `run_certification` table contains the individual measured values, thresholds, pass flags and certification results.
