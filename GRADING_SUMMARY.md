# Grading summary: MarketSim project

| Milestone | Marks | Final grade |
|---|---|---|
| Milestone 1 | 28 / 30 | **37.3 / 40** |
| Milestone 2 | 63.5 / 70 | **27.2 / 30** |

The marks follow the grading scheme in each milestone brief. They are then scaled to the final grade.

## Milestone 1: where points were lost

| Component | Marks | Reason |
|---|---|---|
| Data dictionary and findings | 4 / 5 | **-1** Some numbers in the findings are out of date and contradict the final output (for example, INDEX counted as an unknown symbol). FENM volumes delivered in lots of 100 were not found. |
| Cleaning and integration | 9 / 10 | **-0.5** Duplicates are removed before bad timestamps are rejected, so 52 genuine 10:15 bars of 31 March are lost.<br>**-0.5** The canonical table keeps only the adjusted prices, and the three events on unlisted tickers are missing from the rejects. |

Full marks: Reading and profiling, First metrics, Engineering and reproducibility.

## Milestone 2: where points were lost

| Component | Marks | Reason |
|---|---|---|
| Certification analytics | 13.5 / 14 | **-0.5** Metric 12 is computed, but its precision and recall values were not reported. |
| Scorecard and report | 4 / 6 | **-0.5** The explanations in run_certification say what is checked, not what was found.<br>**-1.5** The report does not link the failed facts to each run's configuration, and it cites evidence files that are not in the repository. |
| Dashboard | 10.5 / 14 | **-2** Data quality tab: no completeness by symbol and day, no chart of the rejection reasons, and the run filter does not reach the tab.<br>**-1** Design: raw labels such as AVG(...) and MAX(...), a leftover markdown link, and a legend with 31 series.<br>**-0.5** checks.sql has three checks, but the match with the dashboard was not recorded. |
| Documentation and reproducibility | 5.5 / 6 | **-0.5** The data dictionary lists the metric tables without their columns. |

Full marks: Warehouse, Data quality, Orchestration.
