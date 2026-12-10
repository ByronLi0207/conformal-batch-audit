# conformal-batch-audit

Checks one batch of split-conformal predictions for two problems: too many misses, and misses that bunch together. A miss is a prediction whose interval or set did not contain the outcome.

A predictor calibrated for 90% coverage misses about 10% of the time on average. But every prediction in a batch uses the same calibration cutoff, so the misses are not independent, and a binomial test on the miss count has the wrong error rate. In the example below, a binomial test at the 5% level raises a false alarm 10.4% of the time; the test in this package does so 4.8% of the time.

![Two batches of 40 predictions with six misses each. The misses are spread out in one and consecutive in the other.](docs/figures/audit-example.png)

Both batches miss 6 of 40. Only the second raises an alert.

## Install

```sh
pip install git+https://github.com/ByronLi0207/conformal-batch-audit
```

Python 3.9 or newer. The package has no dependencies.

## Use

Prepare two CSV files, each with one column named `score`: the calibration scores, and the scores of the batch in the order the predictions were made. A larger score means a worse fit.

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
| `iid` | What a binomial test on the count would have said. |

| Option | Meaning | Default |
| --- | --- | --- |
| `--coverage` | target coverage the predictor was calibrated for | required |
| `--windows` | window lengths to scan for clusters, comma separated | about a tenth and a fifth of the batch |
| `--alpha` | level for the alert | 0.05 |
| `--json` | print exact fractions and all fields as JSON | |

### Fixing the design in advance

The error rate holds when the window lengths, the level and the order of the batch are chosen before the outcomes are seen. `plan` writes those choices to a file, and `audit` runs against it. If the two CSV files are given to `plan`, their SHA-256 digests are stored and checked.

```sh
conformal-batch-audit plan --n-calibration 39 --rank 36 --batch-size 40 \
  --windows 4,7 --alpha 0.05 > plan.json
conformal-batch-audit audit --plan plan.json \
  --calibration examples/calibration.csv --batch examples/clustered.csv
```

Here `rank` is the position of the cutoff among the sorted calibration scores, which for target coverage c and n scores is ⌈(n + 1)c⌉.

### From Python

```python
from conformal_batch_audit import AuditPlan, ExactAudit, score_batch

plan = AuditPlan(n_calibration=39, rank=36, batch_size=40, windows=(4, 7))
scored = score_batch(calibration_scores, batch_scores, plan)
result = ExactAudit(plan).evaluate(scored.misses)
print(result.miss_count, float(result.p_product))   # 6 4.429638996733302e-05
```

All p-values are exact `Fraction` objects.

### From prediction intervals

The calibration and ordered batch CSVs contain observed outcomes `y` and uncalibrated bounds `lower` and `upper` from the same predictor. Each row scores `max(lower - y, y - upper)`. The audit applies cutoff `q` to `[lower - q, upper + q]` and randomizes ties at the cutoff.
Headers ignore case and surrounding spaces. Blank lines are skipped, and numbers such as `"1,008"` are accepted. Reported rows count predictions. The example uses synthetic hourly load in kW.

```text
$ conformal-batch-audit check --intervals --calibration examples/interval-calibration.csv --batch examples/interval-batch.csv --coverage 0.9 --windows 3,4
Batch: 4/12 missed (66.7% covered). Cutoff score 12.0.
ALERT at alpha=1/20 (exact product rule).
  count (diagnostic)     p = 0.060013772
  scan (diagnostic)      p = 0.018181818
  product                p = 0.0018075046
  min (diagnostic)       p = 0.0076742983
  iid (comparison only)  p = 0.02563747
Strongest descriptive window: rows 5–8, 4 misses.
Scope: one predeclared batch under joint score exchangeability with independent tie randomization.
```

## Assumptions and limits

- The calibration and batch scores are exchangeable, and ties at the cutoff are broken at random. Use `plan --closed` if a tie should always count as covered; the result is then conservative.
- One batch, decided in advance. Repeated looks, a sliding window over a stream, or recalibration between batches need a different analysis. For a fixed number of batches that share one calibration set, see `calibrate_horizon` in [validation/r3_reuse.md](validation/r3_reuse.md).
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

This needs [uv](https://docs.astral.sh/uv/). MIT license.

Developed with AI coding assistants under the author's direction.
