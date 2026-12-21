# Task 2 – Certification Report

## 1. Certification Summary

| Run ID | Passed Tests | Total Tests | Certified |
|---|---:|---:|---|
| RUN-2025A | 5 | 5 | YES |
| RUN-2025B | 3 | 5 | NO |  
| RUN-2025C | 2 | 5 | NO |

## 2. Run Analysis

### RUN-2025A – Certified
All five certification checks passed. The run satisfies the defined analytical thresholds.

### RUN-2025B – Not Certified
The run fails the certification thresholds despite showing relatively high excess kurtosis (4.65) and positive correlation by regime (0.157).  

The main weaknesses are:
- Leverage effect (-0.042) does not reach the required negative threshold (<= -0.07).  
- Intraday opening (0.986) and closing (1.011) ratios do not both reach 1.05.  

### RUN-2025C – Not Certified
Only two of the five certification checks pass.

The main weaknesses are:
- Correlation by regime (-0.018) does not meet the minimum stressed-versus-calm difference (>= 0.05).  
- Excess kurtosis (0.84) is below the required threshold (>= 2.0).  
- Leverage effect (0.020) does not meet the required negative threshold (<= -0.07).  

## 3. Conclusion

RUN-2025A is the only certified simulation run.

RUN-2025B and RUN-2025C fail certification because their observed analytical behaviour does not satisfy all required certification thresholds.

The results demonstrate that certification evaluates the combined behaviour of volatility, distribution characteristics, intraday patterns, leverage and regime-dependent correlation rather than relying on a single metric.

## 4. Evidence

The detailed certification results are available in:

- `evidence/run_certification.csv`
- `evidence/metric_regime_detection.csv`
- `evidence/task2/metric5_comparison.csv` and `evidence/task2/metric7_comparison.csv`: metrics 5 and 7 recomputed independently in pandas (`python_validation.py`); both agree with the SQL tables.  

The PostgreSQL `run_certification` table contains the individual measured values, thresholds, pass flags and certification results.