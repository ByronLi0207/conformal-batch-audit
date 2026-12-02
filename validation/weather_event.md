# An event-selected extreme-heat replay

![Observed daily temperatures, their seasonal forecast interval and the highlighted exploratory window](weather_event.svg)

An [official review of the extreme-heat event](https://www2.gov.bc.ca/assets/gov/birth-adoption-death-marriage-and-divorce/deaths/coroners-service/death-review-panel/extreme_heat_death_review_panel_report.pdf#page=3) anchors the first audit date at 2021-06-25. The known event motivated this retrospective batch, and the calendar and windows were specified before replaying its station observations. The example illustrates the output an analyst would inspect. Event selection and daily dependence make the p-values descriptive.

## Protocol and source

Read maximum daily temperature at station `51442`. Fit the seasonal regression on 2015-01-01 through 2020-12-31, calibrate on 2021-05-17 through 2021-06-24 and audit the next 40 calendar days over 2021-06-25 through 2021-08-03. The two prespecified window widths are 4 and 7 calendar days. The [replay plan](weather_event_plan.json) records these choices.

Ordinary least squares fits an intercept and 2 sine/cosine pairs, with month and day mapped to a common leap calendar. The fit uses 2,182 observed days. 10 fit dates and 2 calibration dates lack a temperature. The dates and windows stay fixed. Fit and calibration use the available observations. The predeclared coverage target $c$ is 90%, with rank $k = \lceil c(n + 1) \rceil$ for $n$ available calibration values. Rank 35 among 37 values gives a symmetric half-width of 5.060 °C. Closed endpoints count as covered. This replay has 0 endpoint observations. Misses and ties compare the absolute residual with the same cutoff used in calibration. Reported interval coordinates are for display. When endpoint ties occur, the product and minimum entries use conservative upper bounds over tie completions. Each date retains its chronological position for the window scan.

The [weather data provenance](weather_data.md) records sources, attribution, normalization and refresh instructions.

## Observed audit

The fixed rule misses 4 of 40 observed dates (90.0% coverage). All 40 audit outcomes are observed. The calibrated product p-value crosses the 5% display cutoff.

| Method | p-value |
| --- | ---: |
| Calibrated product | 0.000529438 |
| Calibrated minimum | 0.000348077 |
| Count | 0.375592 |
| Conditional scan | 0.000404858 |
| Independent-binomial reference | 0.389454 |

The plot highlights 2021-06-26 through 2021-06-29, the strongest exploratory window. The [full daily replay](weather_event_replay.csv) retains all labels, source flags and higher precision.

| Audit date | Observed max (°C) | Seasonal forecast (°C) | Interval (°C) | Miss | Source flag |
| --- | ---: | ---: | --- | --- | --- |
| 2021-06-26 | 32.3 | 21.95 | 16.89 to 27.01 | Yes | — |
| 2021-06-27 | 31.1 | 22.02 | 16.96 to 27.08 | Yes | — |
| 2021-06-28 | 31.7 | 22.10 | 17.04 to 27.16 | Yes | — |
| 2021-06-29 | 32.4 | 22.17 | 17.11 to 27.23 | Yes | — |

**Follow-up.** Compare the highlighted observations with the recorded quality flags and nearby independent records. Review the model inputs and the consistently signed residuals before deciding whether an updated forecast is needed. The highlighted window directs inspection and does not establish a change point.

## What the p-values mean here

Pearson lag-one correlations use only adjacent calendar days with both temperatures observed.

| Split | Pairs | Signed residual | Absolute residual |
| --- | ---: | ---: | ---: |
| Fit | 2,172 | 0.669 | 0.449 |
| Calibration | 34 | 0.533 | 0.215 |
| Audit | 39 | 0.699 | 0.684 |

Chronological residuals can remain dependent after adjustment. Treat the weather p-values as descriptive reference values. Formal false-alarm control applies to one predeclared audit under joint exchangeability of calibration and audit scores, averaged over repeated calibration and audit draws. The cutoff crossing in this selected case does not estimate a false-alarm rate or validate a time-series detection procedure.

[Machine-readable summary and exact ranges](weather_event_summary.json)
