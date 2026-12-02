# Exact power of a score-rank scan

The design uses 19 calibration scores, rank 18, a batch of 8, and windows of 2, 3. Assign ranks from least to greatest and keep each rank at its original audit position. At each planned window the scan computes the upper tail of the sum of ranks sampled uniformly without replacement. It takes the smallest such tail across the windows. The null of jointly exchangeable continuous scores gives a uniform distribution over all 40,320 audit-rank permutations. Their exact distribution accounts for overlapping windows.

Use a single boundary on the minimum local tail. The rank scan rejects below `1/56` and rejects at equality with probability `7/15`. This gives exact marginal size 5%, the same as the product and count comparisons with their own randomized boundaries.

Base and calibration scores are independent uniforms. In each alternative, affected audit scores are replaced with their degree-3 roots. Each layout is uniformly translated over the starts for which it fits. The four localized layouts shift the same number of scores. The global layout shifts all audit scores and preserves their within-batch ranks.

For exact rank power, take minus the logarithm of each score. Its distribution is exponential with rate 1 for background and rate 3 for a shifted score. For a labeled descending score order, multiply the rate of the next row divided by the sum of the remaining rates. Enumerate orders, average their masses over the declared translations and sum the masses weighted by the randomized decision. Product and count power use the exact beta integration of the binary miss words. [Miss-word integration](r3_power.md#exact-power-with-nonlinear-score-shifts)

| Layout | Product | Count | Score-rank scan |
| --- | ---: | ---: | ---: |
| Null | 5.00% | 5.00% | 5.00% |
| One block of four | 17.36% | 16.32% | 9.37% |
| Two blocks of two, gap of one | 17.12% | 16.32% | 4.98% |
| Two blocks of two, gap of three | 17.08% | 16.32% | 3.76% |
| Four single positions, gaps of one | 14.38% | 16.32% | 3.97% |
| All eight positions shifted | 30.35% | 30.77% | 5.00% |

A monotone shift of every audit score leaves the ranks unchanged, so rank-scan power equals its size in the global case. Product and count use the calibration cutoff and can detect that shift. The localized rows describe the stated nonlinear score model and small design.

[Exact fractions and design](r5_rank_scan.json)

Run `uv run --locked python -B -m validation.r5_rank_scan` to regenerate, or append `--check` for a read-only comparison.
