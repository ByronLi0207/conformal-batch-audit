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

## More commands

Run these commands from the cloned repository root after the [install steps](#install).
Select a task for the full example and its output.

| Task | Command |
| --- | --- |
| [Check score files](docs/details.md#check-score-files) | `conformal-batch-audit check --help` |
| [Plan a closed interval audit](docs/details.md#plan-a-check-for-prediction-intervals) | `conformal-batch-audit plan --help` |
| [Set a score cutoff rank](docs/details.md#save-a-plan-for-score-files) | `conformal-batch-audit plan --n-calibration 39 --rank 36 --batch-size 40` |
| [Review issued intervals](docs/details.md#review-issued-intervals) | `conformal-batch-audit review-intervals --help` |
| [Summarize issued intervals by day](docs/details.md#summarize-issued-intervals-by-day) | `conformal-batch-audit summarize-intervals --help` |
| [Summarize daily audits](docs/details.md#summarize-daily-audits) | `conformal-batch-audit summarize-audits --help` |
| [Audit real demand forecasts](docs/case-isne.md) | `conformal-batch-audit audit --help` |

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
