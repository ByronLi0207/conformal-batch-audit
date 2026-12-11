# conformal-batch-audit

Use this tool to check a held-out batch before accepting a predictor that uses
split conformal prediction. It asks whether the predictions missed too often,
whether the misses bunched together, or both.

[Open the batch demo](https://byronli0207.github.io/conformal-batch-audit/).

![Two batches of 40 predictions with six misses each. The misses are spread out in one and consecutive in the other.](docs/figures/audit-example.png)

## Install

Use Python 3.9 or newer. The package has no runtime dependencies. Clone the repository for the examples and run the commands below from its root.
```sh
git clone https://github.com/ByronLi0207/conformal-batch-audit
cd conformal-batch-audit
python -m pip install .
```

On macOS with only a `python3` command, install in a virtual environment from the cloned repository root.
```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install .
```

If you have [uv](https://docs.astral.sh/uv/), you can run the command without a separate install. uv picks a suitable Python.
```sh
uvx --from git+https://github.com/ByronLi0207/conformal-batch-audit conformal-batch-audit --help
```

## Check a batch of scores

Choose one batch and fix its row order, the score rule, and the window widths before looking at the outcomes.
The alert assumes exchangeability. Any arrangement of the scores across the calibration and batch positions must be as likely as any other. A shift in the score distribution between calibration and the batch breaks that assumption.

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

## More commands

Run these commands from the cloned repository root after the [install steps](#install).
Select a task for the full example and its output.

| Task | Command |
| --- | --- |
| [Check score files](docs/details.md#check-score-files) | `conformal-batch-audit check --calibration examples/calibration.csv --batch examples/dispersed.csv --coverage 0.9 --windows 4,7 --alpha 0.05 > score-check.txt` |
| [Plan a closed interval audit](docs/details.md#plan-a-check-for-prediction-intervals) | `conformal-batch-audit plan --intervals --closed --n-calibration 19 --coverage 0.9 --batch-size 12 --windows 3,4 > interval-plan.json` |
| [Set a score cutoff rank](docs/details.md#save-a-plan-for-score-files) | `conformal-batch-audit plan --n-calibration 39 --rank 36 --batch-size 40` |
| [Review issued intervals](docs/details.md#review-issued-intervals) | `conformal-batch-audit review-intervals --batch examples/synthetic-dayahead.csv --actual-column actual_load_mw --lower-column p05_load_mw --upper-column p95_load_mw --time-column target_hour_utc --unit MW --output issued-review.csv` |
| [Summarize issued intervals by day](docs/details.md#summarize-issued-intervals-by-day) | `conformal-batch-audit summarize-intervals --batch examples/synthetic-dayahead-two-days.csv --group-by operating_date,feeder_id,model_version --id-column reading_id --actual-column actual_load_mw --lower-column p05_load_mw --upper-column p95_load_mw --unit MW --format markdown --output issued-by-day.md` |
| [Summarize daily audits](docs/details.md#summarize-daily-audits) | Run `audit` for each day with `--misses-output`, then `conformal-batch-audit summarize-audits` (steps in the guide) |
| [Audit real demand forecasts](docs/case-isne.md) | `conformal-batch-audit plan --intervals --closed --coverage 0.9 --n-calibration 168 --batch-size 24 --windows 4,7 > isne-case-plan.json && conformal-batch-audit audit --plan isne-case-plan.json --calibration examples/isne-calibration.csv --batch examples/isne-batch.csv --misses-output isne-case-misses.csv` |

For handoff, [find consecutive misses and compare forecast versions](docs/details.md#find-consecutive-misses), [check forecast pairs before sign-off](docs/details.md#check-forecast-pairs-before-sign-off), [reconcile peak forecasts before sign-off](docs/details.md#reconcile-peak-forecasts-before-sign-off), [export miss flags and locate the strongest window](docs/details.md#locate-missed-predictions), [read exact values and window IDs in JSON](docs/details.md#read-exact-values-in-json), or [verify a saved plan](docs/details.md#verify-a-saved-plan).

The [usage guide](docs/details.md) lists all commands with example output.

## Input format

See the [CSV input rules](docs/details.md#input-format) for score and interval files.

## Limits

See the [audit limits](docs/details.md#limits) for calibration reuse, batch order, and scale.

## Tests

Run `make test`. Tests use [uv](https://docs.astral.sh/uv/).
See the [guide for browser and research checks](docs/details.md#check-the-browser-tables-and-research-reports).

## License and data

MIT license.

The retrospective weather replays use Environment and Climate Change Canada's Daily Climate Observations under the Open Government Licence – Canada. [Data source and licence](validation/weather_data.md)

Developed with AI coding assistants under the author's direction.
