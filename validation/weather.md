# A single chronological weather audit

![Observed daily temperatures and their seasonal forecast interval](weather.svg)

This retrospective handoff emulates an analyst reviewing one frozen seasonal prediction rule on the last date of a planned batch. The rule predicts daily maximum temperature from calendar day alone. Its absolute-error cutoff is held fixed across the batch.

## Protocol and source

Read maximum daily temperature at station `51442`. Fit the seasonal regression on 2015-01-01 through 2023-12-31, calibrate on 2024-06-01 through 2024-07-09 and audit the next 40 calendar days over 2024-07-10 through 2024-08-18. The two prespecified window widths are 4 and 7 calendar days. The [replay plan](weather_plan.json) records these choices.

Ordinary least squares fits an intercept and 2 sine/cosine pairs, with month and day mapped to a common leap calendar. The fit uses 3,259 observed days. 28 fit dates and 5 calibration dates lack a temperature. The dates and windows stay fixed. Fit and calibration use the available observations. The predeclared coverage target $c$ is 90%, with rank $k = \lceil c(n + 1) \rceil$ for $n$ available calibration values. Rank 32 among 34 values gives a symmetric half-width of 5.551 °C. Closed endpoints count as covered. This replay has 0 endpoint observations. Misses and ties compare the absolute residual with the same cutoff used in calibration. Reported interval coordinates are for display. When endpoint ties occur, the product and minimum entries use conservative upper bounds over tie completions. All audit dates retain their positions. Each missing outcome is assigned both possible miss indicators in a sensitivity calculation.

The [weather data provenance](weather_data.md) records sources, attribution, normalization and refresh instructions.

## Observed audit and missing-outcome sensitivity

The fixed rule misses 0 of 38 observed dates (100.0% coverage). The label is unknown on 2024-08-06, 2024-08-14. Across all 4 assignments, coverage over all 40 dates lies between 95.0% and 100.0%. The product p-value crosses the predeclared 5% display cutoff for none of the compatible completions.

| Method | Minimum p | Maximum p |
| --- | ---: | ---: |
| Calibrated product | 0.751669 | 1 |
| Calibrated minimum | 0.751669 | 1 |
| Count | 0.751669 | 1 |
| Conditional scan | 1 | 1 |
| Independent-binomial reference | 0.868183 | 1 |

The selected completion has a scan p-value of 1. The [full daily replay](weather_replay.csv) retains all labels, source flags and higher precision.

**Follow-up.** Every compatible completion stays above the display cutoff. Log the missing source days, check the quality flags, and inspect whether the largest signed residuals tend to run in the same direction before the handoff.

## What the p-values mean here

Pearson lag-one correlations use only adjacent calendar days with both temperatures observed.

| Split | Pairs | Signed residual | Absolute residual |
| --- | ---: | ---: | ---: |
| Fit | 3,233 | 0.686 | 0.490 |
| Calibration | 31 | 0.646 | 0.339 |
| Audit | 35 | 0.612 | 0.163 |

Chronological residuals can remain dependent after adjustment. Treat the weather p-values as descriptive reference values. Formal false-alarm control applies to one predeclared audit under joint exchangeability of calibration and audit scores, averaged over repeated calibration and audit draws. The realized cutoff, seasonal dependence and observation gaps are fixed features of this illustrated handoff.

[Machine-readable summary and exact ranges](weather_summary.json)
