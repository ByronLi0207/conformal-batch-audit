# False alarms across batches that reuse calibration

Use the same rank-36 cutoff from 39 calibration scores to assess successive batches of 40 scores, with scan widths 4 and 7. Freeze the horizon, batch boundaries and row order. The shared-calibration calculation assumes joint exchangeability of the scores in those ordered positions and a single independent uniform ordering within pooled ties. The fresh-calibration column assumes independent calibration and audit repetitions.

| Batches | Shared calibration at 5% per batch | Fresh calibration at 5% per batch | Exact product p-value cutoff for 5% overall | Attained shared-calibration risk |
| ---: | ---: | ---: | ---: | ---: |
| 1 | 4.81% | 4.81% | `56808145803/1179919953190` | 4.81% |
| 2 | 8.89% | 9.40% | `1037456461179/41297198361650` | 4.67% |
| 5 | 18.65% | 21.86% | `542586122549/47196798127600` | 4.91% |
| 10 | 30.51% | 38.95% | `63827324203277/10241705193689200` | 4.95% |

Joint exchangeability gives uniform ranks after assigning a uniform order to each pooled tie group. The calculation of misses only needs the draw for the cutoff tie group. The total miss count across the audit batches has the same beta-binomial law as one batch of the same pooled length. Conditional on $K$ misses, every placement among the $Bm$ audit positions has probability $1/\binom{Bm}{K}$. Let $c_k$ count words with $k$ misses for which the product p-value exceeds the per-batch cutoff. The coefficient of $z^K$ in $(\sum_k c_kz^k)^B$ counts pooled words with no alarms. Weight the coefficients by the corresponding pooled rank probabilities. The largest eligible product p-value gives a planned cutoff with an overall risk at or below the target.

For i.i.d. continuous scores these pooled weights are also the beta moments of the conditional miss probability. Convexity of the conditional probability of no alarms raised to the number of batches gives a shared-calibration risk at most the independent fresh-calibration risk at the same per-batch cutoff.

Copy the threshold as an exact fraction. At the ten-batch boundary, `63827324203277/10241705193689200` attains 4.95%. The former rounded display `0.0062320993` falls below that attainable p-value and gives 4.23%.

When all scores tie, independently rerandomizing the cutoff tie within each batch gives 6.06% probability of any alert at the exact ten-batch boundary. Each batch attains the cutoff exactly, and the independently drawn tie orders make its alerts independent. Use one pooled ordering to implement the shared rank law.

```python
from fractions import Fraction

from conformal_batch_audit import AuditPlan, ExactAudit, calibrate_horizon, score_horizon

plan = AuditPlan(39, 36, 40, (4, 7))
audit = ExactAudit(plan)
calibration = calibrate_horizon(audit, horizon=10, alpha=Fraction("1/20"))
scored = score_horizon(calibration_scores, audit_batches, plan, horizon=10)
alarms = tuple(audit.evaluate(word).p_product <= calibration.cutoff for word in scored.misses)
```

Compute the threshold before observing scores. Decisions are available after all planned batches arrive and the scorer applies one independent tie ordering to the complete horizon. For a replay, use its returned tie code with the same ordered data. Serial dependence, adaptive horizons and changes in the score rule can violate the assumptions. Prospective deployment would require an advance protocol and subsequently observed outcomes.

[Exact fractions and design](r3_reuse.json) · [Method derivation](../paper/method.md)
