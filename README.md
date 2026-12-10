# conformal-batch-audit

Use this tool to check a held-out batch before accepting a predictor that uses split conformal prediction. It asks whether the predictions missed too often, whether the misses bunched together, or both. A miss means the prediction interval or set did not contain the outcome.

Fix the score rule, batch, row order, and window widths before looking at the outcomes. The alert assumes that scores from calibration and the batch are jointly exchangeable. Its false-alarm rate averages over both samples. For a deployed cutoff and a time series with correlated errors, use the results as descriptions of the batch.

![Two batches of 40 predictions with six misses each. The misses are spread out in one and consecutive in the other.](docs/figures/audit-example.png)

Both batches miss 6 of 40. Only the second raises an alert.

## Install

Use Python 3.9 or newer. The package has no runtime dependencies. Clone the repository for the examples and run the commands below from its root.

```sh
git clone https://github.com/ByronLi0207/conformal-batch-audit
cd conformal-batch-audit
python -m pip install .
```

## Check scores

Prepare two UTF-8 CSVs with a `score` column. A larger score means a worse fit. Keep the batch in prediction order. Headers ignore case and surrounding spaces. Extra columns and blank lines are allowed. Quote numbers with commas, such as `"1,008"`. Scores must be finite.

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

Try `examples/dispersed.csv` with the same settings. Window coordinates start at 1 and count predictions. The strongest window helps locate misses. The p-value on the first line makes the decision.

| Option | Meaning |
| --- | --- |
| `--coverage` | Required target coverage, such as `0.9`. |
| `--windows` | Comma-separated window widths. Defaults to 4 and 7 rows, shortened for small batches. |
| `--alpha` | Alert limit. Defaults to `0.05`. |
| `--closed` | Count cutoff ties as covered and use a conservative p-value. |
| `--tie-seed` | Replay a recorded tie order. Find the code in `--details` or `--json`. |
| `--details` | Show diagnostic p-values, the score cutoff, and any verification results. |
| `--json` | Return exact p-values and the alert field. |

For both text and JSON, `check` and `audit` exit 0 for no alert, 1 for an alert, and 2 for an input or design error.

## Plan a check for prediction intervals

Provide `y`, `lower`, and `upper` in both CSVs. The bounds must come from the same predictor before conformal calibration. The tool scores each row as `max(lower - y, y - upper)` and uses cutoff `q` to form `[lower - q, upper + q]`.

Before looking at outcomes, save the output of `plan` with your expected row counts. It checks the window design and converts coverage to a cutoff rank. Add `--closed` to use literal interval containment, including endpoints. The example CSVs contain synthetic load readings.

```sh
conformal-batch-audit plan --intervals --closed --n-calibration 19 \
  --coverage 0.9 --batch-size 12 --windows 3,4 > interval-plan.json
conformal-batch-audit audit --plan interval-plan.json \
  --calibration examples/interval-calibration.csv --batch examples/interval-batch.csv
```

```text
ALERT: Count and clustering p-value upper bound = 0.0018075046 (limit 0.05). Review examples/interval-batch.csv.
Batch: 4/12 missed (66.7% covered).
Windows checked: 3, 4 rows.
Strongest window: rows 5–8, 4 misses (timestamp: 2025-01-15T04:00:00Z to 2025-01-15T07:00:00Z).
Scope: one batch fixed in advance, with exchangeable scores. Cutoff ties count as covered.
```

Omit `--intervals` in `plan` for score files, or use `check --intervals` for a direct check. Use a known cutoff rank with `plan --rank` in place of `--coverage`. The [plan guide](docs/details.md) covers replay codes, optional file verification, and JSON fields.

## Locate missed predictions

Pass `--misses-output FILE` to `check` or `audit` to write one CSV row per prediction. The UTF-8 CSV keeps the original columns and adds `row_number` (one-based prediction order) and `missed` (`true` or `false`). Interval batches also add `calibrated_lower`, `calibrated_upper`, and `actual_y`. If a new name is already in use, the added column gets a suffix such as `_2`.

The strongest window shows endpoints from the first unique match among `timestamp`, `time`, and `id`, in that order. Use `--id-column` to select another column with a value on every row. Column matching ignores case and surrounding spaces. With randomized ties, a value at a calibrated endpoint can be marked missed.

Run this example from the root of the cloned repository. The batch contains synthetic feeder load readings in kW.

```sh
conformal-batch-audit check --intervals --closed --coverage 0.9 --windows 3,4 \
  --calibration examples/interval-calibration.csv --batch examples/feeder-batch.csv \
  --id-column reading_id --misses-output feeder-misses.csv
```

```text
ALERT: Count and clustering p-value upper bound = 0.0046807862 (limit 0.05). Review examples/feeder-batch.csv.
Batch: 4/12 missed (66.7% covered).
Windows checked: 3, 4 rows.
Strongest window: rows 5–8, 4 misses (reading_id: F07-20250116-0400 to F07-20250116-0700).
Scope: one batch fixed in advance, with exchangeable scores. Cutoff ties count as covered.
```

## From Python

```python
from conformal_batch_audit import AuditPlan, ExactAudit, score_batch

calibration_scores = range(1, 40)
batch_scores = [0] * 12 + [40] * 6 + [0] * 22
plan = AuditPlan(n_calibration=39, rank=36, batch_size=40, windows=(4, 7))
scored = score_batch(calibration_scores, batch_scores, plan)
result = ExactAudit(plan).evaluate(scored.misses)
print(result.miss_count, float(result.p_product))   # 6 4.429638996733302e-05
```

All p-values are exact `Fraction` objects.

## Limits

- Use one batch fixed in advance. For a fixed number of batches sharing one calibration set, see [calibration reuse](validation/r3_reuse.md).
- Large batches and wide windows can exceed the exact table budget. Check your design with `plan`. See the [scale benchmark](validation/benchmark.md).
- Sorting by anything related to the scores can invalidate the clustering test.
- Adding a miss can raise the combined p-value because the clustering test is conditional on the count. The count test alone never does this.

## More

- Open `docs/index.html` from a local clone to compare the two example batches.
- See the [method](paper/method.md) and the [independent checks](validation/README.md).
- The retrospective weather replays use Environment and Climate Change Canada's Daily Climate Observations under the Open Government Licence – Canada. [Data source and licence](validation/weather_data.md)

## Tests

```sh
make test
```

Tests use [uv](https://docs.astral.sh/uv/). For Node.js browser parity, run `make browser-check`. For research report checks, run `make research-check`. MIT license.

Developed with AI coding assistants under the author's direction.
