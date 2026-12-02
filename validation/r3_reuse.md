# False alarms across batches that reuse calibration

Use the same rank-36 cutoff from 39 calibration scores to assess successive batches of 40 scores, with scan widths 4 and 7. All calibration and audit scores are drawn independently from one continuous distribution. Batch boundaries and the total number of looks are fixed before the data. The calculation averages over new calibration samples.

| Batches | Shared calibration at 5% per batch | Fresh calibration at 5% per batch | Product p-value cutoff for 5% overall | Attained shared-calibration risk |
| ---: | ---: | ---: | ---: | ---: |
| 1 | 4.81% | 4.81% | 0.048145762 | 4.81% |
| 2 | 8.89% | 9.40% | 0.025121715 | 4.67% |
| 5 | 18.65% | 21.86% | 0.011496249 | 4.91% |
| 10 | 30.51% | 38.95% | 0.0062320993 | 4.95% |

Given the cutoff's true miss probability $u$, batch alarms are independent. Let $c_k$ be the number of binary words with $k$ misses for which the product p-value exceeds the given per-batch cutoff. The probability of no alarm across $B$ batches is the expectation of $(\sum_k c_k u^k(1-u)^{m-k})^B$ over the beta law of $u$. Integer coefficient convolution and beta moments evaluate this probability exactly. The planned cutoff is the largest attainable product p-value whose integrated chance of at least one alarm meets the overall level.

Shared calibration couples the alarm risks. At the same per-batch cutoff, convexity of the power of the conditional no-alarm probability makes the shared-calibration chance of any alarm at most the fresh-calibration chance. The calculation applies to a fixed horizon and i.i.d. continuous scores. Serial dependence, adaptive horizons and changes in the score rule require their own analyses. Prospective deployment would require an advance protocol and subsequently observed outcomes.

[Exact fractions and design](r3_reuse.json) · [Method derivation](../paper/method.md)
