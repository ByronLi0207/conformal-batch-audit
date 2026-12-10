# conformal-batch-audit

Use this tool to check a held-out batch before accepting a predictor that uses
split conformal prediction. It asks whether the predictions missed too often,
whether the misses bunched together, or both.

![Two batches of 40 predictions with six misses each. The misses are spread out in one and consecutive in the other.](docs/figures/audit-example.png)

## Install

Use Python 3.9 or newer. The package has no runtime dependencies. Clone the repository for the examples and run the commands below from its root.

```sh
git clone https://github.com/ByronLi0207/conformal-batch-audit
cd conformal-batch-audit
python -m pip install .
```

## Check a batch of scores

Choose one batch and fix its row order, the score rule, and the window widths before looking at the outcomes.
The alert assumes that scores from calibration and the batch are jointly exchangeable.

This example raises an alert. `check` and `audit` exit with code 0 for no alert,
1 for an alert, and 2 for an input or design error.

```sh
conformal-batch-audit check --calibration examples/calibration.csv \
  --batch examples/clustered.csv --coverage 0.9
```

```text
ALERT: Count and clustering p = 4.429639e-05 (limit 0.05). Review examples/clustered.csv.
Batch: 6/40 missed (85.0% covered).
Windows checked: 4, 7 rows.
Strongest window: rows 13–19, 6 misses.
Scope: one batch fixed in advance, with exchangeable scores. Cutoff ties are broken at random.
```

A miss means the prediction interval or set did not contain the outcome.
The p-value on the first line makes the decision.
The strongest window locates all six misses in rows 13–19, counting from 1.

## More commands

| Task | Commands and examples |
| --- | --- |
| Check spread-out misses or change coverage, windows, and the alert limit | [Run a score check](docs/details.md#check-score-files) |
| Plan and run a closed interval audit | [Save the interval plan, then run the audit](docs/details.md#plan-a-check-for-prediction-intervals) |
| Set a cutoff rank and record the input files | [Save and run a score plan](docs/details.md#save-a-plan-for-score-files) |
| Verify a saved score plan | [Record and check the plan digest](docs/details.md#verify-a-saved-plan) |
| Raise an alert based on miss count | [Choose the alert rule](docs/details.md#choose-what-raises-an-alert) |
| Show diagnostics and replay cutoff ties | [Read diagnostics and replay ties](docs/details.md#read-diagnostics-and-replay-ties) |
| Get exact values and window IDs in JSON | [Read JSON fields](docs/details.md#read-exact-values-in-json) |
| Export miss flags and label the strongest window | [Export the flags](docs/details.md#locate-missed-predictions) |
| Use the audit in Python | [Run the Python example](docs/details.md#from-python) |
| Check real day-ahead demand forecasts | [New England electricity demand](docs/case-isne.md) |
| Report issued coverage or collect daily audits | [Review issued intervals](docs/details.md#review-issued-intervals), [Summarize daily audits](docs/details.md#summarize-daily-audits) |
| Summarize issued coverage by day ([example](docs/details.md#summarize-issued-intervals-by-day)) | `conformal-batch-audit summarize-intervals --batch examples/synthetic-dayahead-month.csv --group-by operating_date,feeder_id,model_version --id-column reading_id --actual-column actual_load_mw --lower-column p05_load_mw --upper-column p95_load_mw --unit MW --format markdown --output issued-by-day.md` |
| Compare batches in a browser | [40-row interactive example](docs/details.md#compare-batches-in-your-browser) |

## Input format

- Use two distinct UTF-8 CSV files and keep the batch in prediction order.
- Use a `score` column with finite values. A larger score means a worse fit.
- For intervals, use `y`, `lower`, and `upper` in both files.
- Headers must be unique after ignoring case and surrounding spaces. Extra columns and blank lines are allowed.
- Use `.` as the decimal point and quote numbers with thousands commas, such as `"1,250.5"`.

## Limits

- The false-alarm rate averages over calibration and the batch. For a deployed cutoff
  and a time series with correlated errors, use the results as descriptions of the batch.
- For a fixed number of batches sharing one calibration set, see [calibration reuse](validation/r3_reuse.md).
- Large batches and wide windows can exceed the exact table budget. Check your design with `plan`. See the [scale benchmark](validation/benchmark.md).
- Sorting by anything related to the scores can invalidate the clustering test.
- Adding a miss can raise the combined p-value because the clustering test is conditional on the count. The count test alone never does this.

## Tests

Run `make test`. Tests use [uv](https://docs.astral.sh/uv/).
See the [guide for browser and research checks](docs/details.md#check-the-browser-tables-and-research-reports).

## License and data

MIT license.

The retrospective weather replays use Environment and Climate Change Canada's Daily Climate Observations under the Open Government Licence – Canada. [Data source and licence](validation/weather_data.md)

Developed with AI coding assistants under the author's direction.
