# Run calibration and a likelihood reference

## Matching runs at the same marginal size

The reference plan uses 39 calibration scores, rank 36, a batch of 40, and windows of 4, 7. Both the longest run and the chain allowing one covered position between misses use their exact conditional tail given the miss total. To obtain a single marginal boundary, pool each conditional tail's probability masses against the beta-binomial law of that total. Randomize on the boundary to attain exactly 5%. The alternative conditional policy spends 5% separately at every total. The marginal policies reach conditional size 14.14% at K=35 for the run and 12.53% at K=30 for the chain.

The following exact powers hold the miss-count distribution fixed at the null. Misses are placed in the declared runs, with an extra miss in the first run for odd totals. Shorten the prescribed gap when the batch cannot fit it. Translating a layout within the batch preserves these statistics. All columns spend the same 5% marginal size.

| Layout | Product | Count | Scan, marginal | Run, conditional | Run, marginal | Chain, conditional | Chain, marginal |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| One contiguous run | 67.46% | 5.00% | 71.20% | 83.70% | 82.85% | 76.11% | 82.85% |
| Two balanced runs with one intervening coverage | 67.46% | 5.00% | 71.20% | 42.22% | 48.81% | 76.11% | 82.85% |
| Two balanced runs with up to eight intervening coverages | 16.58% | 5.00% | 28.27% | 42.22% | 48.81% | 14.50% | 19.56% |

For the interrupted layout, pooled marginal calibration raises the longest-run power from 42.22% to 48.81%. The gap-tolerant chain keeps its advantage over the longest run under either allocation.

## Exact power with nonlinear score shifts

The second plan uses 19 calibration scores, rank 18, a batch of 14, and windows of 3, 5. Calibration and background scores are independent Uniform(0,1). Every shifted layout replaces 6 independent uniforms by their degree-3 roots and starts uniformly among its admissible translations. The miss probability at a shifted position conditional on cutoff t is 1−t^d, with d the root degree. It is 1−t at a background position. Conditional on t the bits are independent.

If s positions are shifted and a shifted and b background positions miss, the word likelihood at that translation is

```text
(1 − t^d)^a t^[d(s − a)] (1 − t)^b t^[m − s − b].
```

Expand (1−t^d)^a and integrate each term against the Beta(q,n+1−q) cutoff density. Average the exact rational masses over the possible translations. The likelihood benchmark orders words by their likelihood under the **one block of six** alternative divided by their null likelihood. Of the 16,384 possible words, the rule rejects those with ratio above 2.36342, and rejects at that boundary with probability 55.1510%. The exact ratio and probability are in the machine-readable results.

| Layout | Product | Count | Scan, marginal | Run, conditional | Run, marginal | Chain, conditional | Chain, marginal | Likelihood |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Null | 5.00% | 5.00% | 5.00% | 5.00% | 5.00% | 5.00% | 5.00% | 5.00% |
| One block of six | 18.90% | 16.79% | 14.04% | 7.77% | 13.60% | 7.83% | 15.19% | 21.09% |
| Three blocks of two, gaps of one | 16.93% | 16.79% | 10.09% | 5.50% | 9.54% | 6.19% | 11.31% | 18.50% |
| Two blocks of three, gap of five | 16.70% | 16.79% | 8.29% | 5.73% | 11.06% | 4.64% | 7.81% | 12.29% |

The Neyman–Pearson likelihood rule is tailored to the declared contiguous-shift law. Its ranking is evaluated unchanged on the other layouts. For the widely separated blocks, its power is 12.29% and the count rule's power is 16.79%. The count rule has the same power for each shifted layout because the number of scores drawn from each distribution is held fixed. The score deformation and block layouts are synthetic. Prospective detection and intervention value require new observations under a frozen plan.

[Study design](r3_power_design.json) · [Exact null rates, boundaries and powers](r3_power.json)

Run `uv run --locked python -B -m validation.r3_power` to regenerate, or append `--check` for a read-only comparison.
