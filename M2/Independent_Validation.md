Two SQL metric tables were independently validated using Python and pandas.

For Metric 5, annualised realised volatility and Parkinson volatility were recalculated independently for all 93 run-security combinations. Both calculations matched the SQL results.

For Metric 7, skewness and excess kurtosis were independently recalculated for the three runs. Both calculations matched the SQL results.

The Python and SQL outputs agreed across all tested observations, with only negligible floating-point precision differences. Therefore, both metric tables passed independent validation.