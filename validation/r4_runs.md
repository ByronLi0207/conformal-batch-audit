# Exact comparison with the total-runs diagnostic

The Wald–Wolfowitz statistic counts consecutive runs of like symbols. For an audit word it counts both runs of misses and runs of covered predictions. The lower tail targets fewer runs than expected under uniform placement at the same miss total. Its interpretation concerns overall alternation across the batch. [Wald and Wolfowitz, 1940](https://doi.org/10.1214/aoms/1177731909)

At a fixed miss total, count words by alternating the two kinds of runs. For a given starting bit and total run count, the number of runs of each bit is fixed. Count the positive compositions of the miss total and coverage total into their respective numbers of runs. Add the counts for both starting bits, and divide by the binomial word count to obtain the exact conditional distribution.

Pool the conditional lower-tail p-value masses over the shared-cutoff beta-binomial count law. A single marginal boundary rejects below the conditional fraction `1/7` and at equality with probability `106692071/129739974` (82.24%). Both methods in the table attain exactly 5% under the same null using randomized boundaries.

The plan uses 19 calibration scores, rank 18, a batch of 14, and windows of 3, 5. The calculation sums exact probabilities over all 16,384 words for the same translated degree-3 score shifts as the R3 study.

| Layout | Product | Total runs, lower tail |
| --- | ---: | ---: |
| Null | 5.00% | 5.00% |
| One block of six | 18.90% | 6.76% |
| Three blocks of two, gaps of one | 16.93% | 4.86% |
| Two blocks of three, gap of five | 16.70% | 6.38% |

The two methods weight placement evidence differently. Total runs measures alternation, while the product incorporates the count of misses and the most concentrated planned window. The alternatives are synthetic and their rejection probabilities describe the declared score models.

[Exact evidence](r4_runs.json) · [Shared score-shift design and derivation](r3_power.md)

Run `uv run --locked python -B -m validation.r4_runs` to regenerate, or append `--check` for a read-only comparison.
