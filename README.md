# conformal-batch-audit

Checks one batch of split-conformal predictions for two problems: too many misses, and misses that bunch together. A miss is a prediction whose interval or set did not contain the outcome.

A predictor calibrated for 90% coverage misses about 10% of the time on average. Predictions in a batch share the same cutoff, so their misses are dependent. For the design below, a 5% binomial test has a false-alarm rate of 10.4%. The exact product test has a false-alarm rate of 4.8%.

![Two batches of 40 predictions with six misses each. The misses are spread out in one and consecutive in the other.](docs/figures/audit-example.png)

Both batches miss 6 of 40. Only the second raises an alert.

## Install

Use a Python 3.9 or newer environment. The package has no runtime dependencies. The clone provides the example files. Run the remaining commands from its root.

```sh
pip install git+https://github.com/ByronLi0207/conformal-batch-audit
git clone https://github.com/ByronLi0207/conformal-batch-audit
cd conformal-batch-audit
```

## Use

Prepare two UTF-8 CSV files with a `score` column. Use one for calibration scores and one for batch scores in prediction order. A larger score means a worse fit.

Headers ignore case and surrounding spaces. Extra columns and blank lines are allowed. Quote numbers with commas, such as `"1,008"`. Required values must be present and finite. Window positions count predictions starting at 1.

```sh
conformal-batch-audit check --calibration examples/calibration.csv \
  --batch examples/clustered.csv --coverage 0.9 --windows 4,7
```

```text
Batch: 6/40 missed (85.0% covered). Cutoff score 0.9.
ALERT at alpha=1/20 (exact product rule).
  count (diagnostic)     p = 0.25346762
  scan (diagnostic)      p = 5.3407948e-05
  product                p = 4.429639e-05
  min (diagnostic)       p = 3.3351794e-05
  iid (comparison only)  p = 0.20627267
Strongest descriptive window: rows 13–19, 6 misses.
Scope: one predeclared batch under joint score exchangeability with independent tie randomization.
```

| Line | Meaning |
| --- | --- |
| `count` | Is the number of misses too high? |
| `scan` | Given that number, are the misses too concentrated in some window? |
| `product` | The two combined. This decides the alert. |
| `min` | A diagnostic based on the smaller of the count and scan p-values. |
| `iid` | What a binomial test on the count would have said. |

| Option | Meaning | Default |
| --- | --- | --- |
| `--coverage` | target coverage the predictor was calibrated for | required |
| `--windows` | window lengths to scan for clusters, comma separated | about a tenth and a fifth of the batch (1 for a one-row batch) |
| `--alpha` | level for the alert | 0.05 |
| `--json` | print exact fractions and all fields as JSON | |

### Fixing the design in advance

Choose the window lengths, level and batch order before seeing outcomes. Save the JSON printed by `plan`, then pass it to `audit`. If you give `plan` both score CSVs, it records their SHA-256 digests for `audit` to check.

```sh
conformal-batch-audit plan --n-calibration 39 --rank 36 --batch-size 40 \
  --windows 4,7 --alpha 0.05 > plan.json
conformal-batch-audit audit --plan plan.json \
  --calibration examples/calibration.csv --batch examples/clustered.csv
```

For target coverage c and n calibration scores, the cutoff rank is ⌈(n + 1)c⌉. The rank must be at most n.

### From Python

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

### From prediction intervals

With `check --intervals`, both CSVs use observed outcomes `y` and uncalibrated bounds `lower` and `upper` from the same predictor. Each row scores `max(lower - y, y - upper)`. The audit applies cutoff `q` to `[lower - q, upper + q]` and randomizes ties at the cutoff.
Use `score` CSVs for `plan` and `audit`. The interval example uses synthetic hourly load in kW.

```sh
conformal-batch-audit check --intervals --calibration examples/interval-calibration.csv \
  --batch examples/interval-batch.csv --coverage 0.9 --windows 3,4
```

```text
Batch: 4/12 missed (66.7% covered). Cutoff score 12.0.
ALERT at alpha=1/20 (exact product rule).
  count (diagnostic)     p = 0.060013772
  scan (diagnostic)      p = 0.018181818
  product                p = 0.0018075046
Strongest descriptive window: rows 5–8, 4 misses.
```

The output also lists the `min` and `iid` comparison lines and the scope of the claim.

## Assumptions and limits

- The calibration and batch scores are exchangeable, and ties at the cutoff are broken at random. Use `plan --closed` if a tie should always count as covered; the result is then conservative.
- One batch, decided in advance. Repeated looks, a sliding window over a stream, or recalibration between batches need a different analysis. For a fixed number of batches that share one calibration set, see `calibrate_horizon` in [validation/r3_reuse.md](validation/r3_reuse.md).
- Exact tables grow with the batch size and window widths. For a window workspace error, use shorter clustering windows or a smaller batch fixed in advance. For a count workspace error, use a smaller batch. Windows of length 1 or of the whole batch cannot detect clusters. See the [scale benchmark](validation/benchmark.md).
- Sorting the batch by anything related to the scores breaks the clustering test.
- Adding one more miss can raise the combined p-value, because the clustering test is conditional on the count. The count test alone never does this.

## More

- [docs/index.html](docs/index.html) is a page where the misses can be moved around by hand. It works from a local copy.
- [docs/details.md](docs/details.md) covers plan files, tie handling and the JSON fields.
- [paper/method.md](paper/method.md) has the derivation.
- [validation/README.md](validation/README.md) lists the checks against brute-force enumeration, R and simulation, and two replays on public weather forecasts.

## Tests

```sh
make test
```

Tests need [uv](https://docs.astral.sh/uv/) and Node.js. MIT license.

Developed with AI coding assistants under the author's direction.
