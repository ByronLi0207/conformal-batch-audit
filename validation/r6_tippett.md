# Randomized-component Tippett comparison

Use the original 40-position design and the same count-preserving alternatives. The null beta-binomial miss count is retained in each alternative. Conditional on that count, put the misses in the declared layout with the gap shortened when required.

For an observed count $k$, draw a uniform value on the interval from the strict count upper tail to the inclusive count upper tail. For the observed scan statistic draw another uniform value on the interval from its strict to its inclusive conditional tail. The two auxiliary random draws are independent. Under the null the conditional scan draw is uniform on [0, 1] at every count and is independent of the count draw given that count. Its conditional law is constant in the count, so the two randomized tails are independent uniforms marginally.

The Tippett rule rejects when their minimum is at or below $1 - \sqrt{1-\alpha}$. Here that boundary is approximately 0.025320565519. The ordinary discrete count and scan p-values require their discrete joint calibration. [Independent-p-value combination](https://doi.org/10.1002/hbm.23115)

For a given word the two rejection chances are the fractions of the respective uniform intervals below the boundary. Combine them by the probability of their union and integrate against the same beta-binomial law. A rational bracket for the square root gives rigorous outward bounds on the Tippett results. The product and minimum rules randomize only on their joint-test boundary. All three rules have exactly 5% marginal null size and no power estimate uses Monte Carlo sampling.

| Layout | Product | Minimum | Randomized Tippett |
| --- | ---: | ---: | ---: |
| Null | 5.00000% | 5.00000% | 5.00000% |
| One contiguous run | 67.46013% | 67.46013% | 70.56021% |
| Two balanced runs, one intervening nonmiss | 67.46013% | 67.46013% | 70.56021% |
| Two balanced runs, up to eight intervening nonmisses | 16.58117% | 13.95915% | 14.91367% |

Tippett gains when misses fall in a single run or an interrupted run in this design. The product gains in the wider separation case. The ranking depends on the layout.

[Exact fractions and Tippett brackets](r6_tippett.json) · [Original count-preserving layouts](r2_study.md#exact-count-preserving-clusters)

Run `uv run --locked python -B -m validation.r6_tippett` to regenerate, or append `--check`.
