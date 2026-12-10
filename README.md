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

For `check`, `plan`, and `audit`, the table shows the part after
`conformal-batch-audit`. Follow the links for full commands and examples.

| Task | Command or option | Guide |
| --- | --- | --- |
| Check a batch with spread-out misses | `check --batch examples/dispersed.csv` | [Compare score checks](docs/details.md#check-score-files) |
| Choose coverage, window widths, and an alert limit | `check --coverage 0.9 --windows 4,7 --alpha 0.05` | [Check options](docs/details.md#check-score-files) |
| Check intervals and cover cutoff ties | `check --intervals --closed` | [Write out the missed rows](docs/details.md#locate-missed-predictions) |
| Save a plan for intervals | `plan --intervals --closed --n-calibration 19 --batch-size 12` | [Plan an interval check](docs/details.md#plan-a-check-for-prediction-intervals) |
| Run a saved plan | `audit --plan interval-plan.json` | [Run an interval audit](docs/details.md#plan-a-check-for-prediction-intervals) |
| Set a cutoff rank and record the input files | `plan --rank 36`, `--calibration`, `--batch` | [Save a plan for scores](docs/details.md#save-a-plan-for-score-files) |
| Verify a saved plan | `shasum -a 256 audit-plan.json` and `audit --plan-sha256` | [Check a plan digest](docs/details.md#verify-a-saved-plan) |
| Raise an alert based on miss count | `plan --alarm-rule count` | [Choose the alert rule](docs/details.md#choose-what-raises-an-alert) |
| Show p-values and the cutoff | `check --details` | [Read diagnostics](docs/details.md#read-diagnostics-and-replay-ties) |
| Replay a cutoff tie order | `check --tie-seed 0x1` | [Replay ties](docs/details.md#read-diagnostics-and-replay-ties) |
| Get exact values in JSON | `audit --json` | [Read JSON fields](docs/details.md#read-exact-values-in-json) |
| Export miss flags and label the strongest window | `check --id-column reading_id --misses-output feeder-misses.csv` | [Export the flags](docs/details.md#locate-missed-predictions) |
| Use the audit in Python | `python` | [Python example](docs/details.md#from-python) |
| Compare batches in a browser | `docs/index.html` | [Open the comparison](docs/details.md#compare-batches-in-your-browser) |
| Check the browser tables | `make browser-check` | [Run the checks](docs/details.md#check-the-browser-tables-and-research-reports) |
| Check the research reports | `make research-check` | [Run the checks](docs/details.md#check-the-browser-tables-and-research-reports) |

## Input format

- Use separate UTF-8 CSVs and keep the batch in prediction order.
- Use a `score` column with finite values. A larger score means a worse fit.
- For intervals, use `y`, `lower`, and `upper` in both files.
- Headers ignore case and surrounding spaces. Extra columns and blank lines are allowed.
- Quote numbers with commas, such as `"1,008"`.

## Limits

- Fix the score rule, batch, row order, and window widths before looking at the outcomes.
- The alert assumes that scores from calibration and the batch are jointly exchangeable.
  Its false-alarm rate averages over both samples. For a deployed cutoff and a
  time series with correlated errors, use the results as descriptions of the batch.
- Use one batch fixed in advance. For a fixed number of batches sharing one calibration set, see [calibration reuse](validation/r3_reuse.md).
- Large batches and wide windows can exceed the exact table budget. Check your design with `plan`. See the [scale benchmark](validation/benchmark.md).
- Sorting by anything related to the scores can invalidate the clustering test.
- Adding a miss can raise the combined p-value because the clustering test is conditional on the count. The count test alone never does this.

## Tests

Run `make test`. Tests use [uv](https://docs.astral.sh/uv/).

## License and data

MIT license.

The retrospective weather replays use Environment and Climate Change Canada's Daily Climate Observations under the Open Government Licence – Canada. [Data source and licence](validation/weather_data.md)

Developed with AI coding assistants under the author's direction.
