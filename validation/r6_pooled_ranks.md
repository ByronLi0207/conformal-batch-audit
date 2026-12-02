# Exact power of a pooled-rank scan

Use 19 calibration scores, 8 ordered audit scores, and windows of 2, 3. Rank calibration and audit scores together, then keep each audit rank in its original position. Take the smallest fixed-window rank-sum upper tail across all planned windows. Each local tail samples ranks without replacement from the complete pooled rank set.

The pooled local-tail boundary is `2/351`. Under joint exchangeability of continuous scores, the null assigns distinct pooled ranks uniformly to ordered audit positions. Of its 89,513,424,000 assignments, 3,812,346,080 give a statistic strictly below the boundary and 1,212,637,600 equal it. Reject at equality with probability `4145782/7578985` to attain exactly 5%. Ranks below 20 cannot contribute to an eligible window even alongside the largest other ranks. They can be left unresolved when counting both events.

For the score-shift comparison, use the same independent uniforms and degree-3 roots of uniforms as the within-audit scan. Each localized shift starts uniformly over its admissible translations. Taking negative logarithms turns the scores into exponential arrival times with rates one and 3. For a specific descending score-order prefix, multiply each selected row's rate divided by the remaining total rate. A calibration selection sums over the remaining calibration identities. The enumeration groups prefixes by length, number of calibration selections and locations of shifted selections among the descending ranks. It stops at a strict rejection and otherwise resolves the highest relevant rank band. Sum those exact prefix masses and the randomized fraction of boundary cases. No simulated samples enter the threshold or the power results.

| Layout | Product | Count | Within-audit rank scan | Pooled-rank scan |
| --- | ---: | ---: | ---: | ---: |
| Null | 5.0000% | 5.0000% | 5.0000% | 5.0000% |
| One block of four | 17.3607% | 16.3225% | 9.3718% | 18.2161% |
| Two blocks of two, gap of one | 17.1230% | 16.3225% | 4.9786% | 13.8834% |
| Two blocks of two, gap of three | 17.0828% | 16.3225% | 3.7650% | 12.6725% |
| Four single positions, gaps of one | 14.3774% | 16.3225% | 3.9744% | 10.8663% |
| All eight positions shifted | 30.3487% | 30.7703% | 5.0000% | 22.3253% |

For one shifted block, the pooled-rank scan has power 18.2161% and the product has 17.3607%. When all audit scores are transformed, the pooled ranks retain information about their relative level compared with calibration. The pooled scan then has power 22.3253% and the within-audit scan has 5.0000%. The rankings apply to these stated designs and alternatives.

[Exact fractions and boundaries](r6_pooled_ranks.json) · [Score-shift model and within-audit reference](r5_rank_scan.md)

Run `uv run --locked python -B -m validation.r6_pooled_ranks` to regenerate, or append `--check`.
