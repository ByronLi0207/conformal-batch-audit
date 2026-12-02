# Validation

## Analytic and implementation checks

The audit uses rational tails and integer word counts. [Exact evidence](exact.json) reproduces the README examples and exact nonrandomized null sizes. An independent reference enumerates the short-design calibration label subsets and binary words, then evaluates the local and joint tails by direct summation. The clustered example's scan is also checked against a closed-form span count. The [base R check](reference-r.txt) compares all count masses, binomial upper tails and local hypergeometric tails to the values exported in [reference cells](reference_cells.csv).

The [browser check](browser.md) compares exact fractions, the selected window and the alarm decision to the installed Python package. The [scale study](benchmark.md) uses fresh bounded workers for the requested window families and batch sizes. Exact setup, reusable-table latency and total peak process memory are reported independently.

The [closed-endpoint example](r2_closed.json) reproduces the maximum p-value over both completions of one cutoff tie and its original count envelope. Independent labeled permutations in the Python tests verify the bound for several cutoff ties and show why checking just the all-covered and all-missed assignments can miss the maximum.

## Matched-size simulation

![Heatmaps of paired product minus minimum p-value power across burst widths, strengths and background shifts](power.svg)

The [study design](design.json) specifies the seed, cases and **20,000 replicates per case**. Draw the cutoff of the reference uniform score model from its exact Beta order-statistic law. Draw independent uniform audit scores and add the declared background shift across the batch. Add a second shift over a contiguous block whose start is uniform among admissible positions. Use identical simulated inputs and the same boundary uniform for the product, minimum, count and scan methods within each replicate. Boundary randomization puts all four procedures at exact size **5%**. The production alarm uses nonrandomized p-value comparisons.

Two special alternatives fix the question being asked. A pure global uplift perturbs scores at every position. In the count-preserving alternative, draw a null batch and, with the stated mixture probability, move its same number of misses into a random contiguous run. This leaves the count decision identical to its null counterpart on each coupled draw. It can change the scan decision even when it changes no counts.

| Contrast | Exact-size randomized comparison | Ordinary product and comparator power in the same simulated draws |
| --- | --- | --- |
| Width-12 burst, shift 0.40, zero background shift | Product minus minimum +10.45 percentage points (pointwise 95% Monte Carlo interval 9.92 to 10.97). | 62.080% and 51.855%. |
| Width-2 burst, shift 0.40, background shift 0.10 | Product minus minimum −4.98 points (pointwise interval −5.42 to −4.54). | 33.015% and 39.170%. |

In the exact-size comparison, a pure global shift of 0.10 gives 34.44% count power and 26.10% product power. When miss counts stay fixed and every word is moved into one cluster, the scan rejects 73.30% and product rejects 67.28%. Count retains its null behavior in that case.

This is a prespecified comparison at one calibration and window design. The largest gain and loss summarize the simulated grid. Their intervals describe pointwise Monte Carlo uncertainty and do not adjust for selecting an extreme cell. [Power and marginal MCSE](power.csv) · [Paired differences, MCSE and intervals](paired.csv) · [Machine-readable summary](study.json)

The confirmation study evaluates both selected cases using fresh random streams and reports simultaneous Monte Carlo intervals for the original burst grid. [Simultaneous uncertainty and independently simulated estimates](r5_power_confirmation.md)

The [cross-design study](r1_study.md) reports ordinary nonrandomized power alongside the equal-size comparisons and adds an exact conditional longest-run baseline. The [cluster study](r2_study.md) calculates ordinary power exactly for the original pure contiguous run. It also compares conditional and marginal scan matching at the same marginal size, examines separated clusters under the same miss-count law, and simulates score shifts with a common shift budget across layouts.

The [run and likelihood study](r3_power.md) also matches the run rules by marginal size. It uses a second design with nonlinear score shifts and exact word enumeration to compare the product test with a likelihood rule tailored to one prespecified alternative.

The [total-runs comparison](r4_runs.md) applies the Wald–Wolfowitz lower-tail diagnostic to the same nonlinear score shifts. Both the product and total-runs rules attain the same exact marginal null size under the shared-cutoff law.

The [score-rank scan](r5_rank_scan.md) uses the full ranked audit scores and calibrates overlapping windows by exact permutation enumeration. The comparison with product and count holds marginal null size fixed and gives exact powers for the same shifted score samples.

The [pooled-rank comparison](r6_pooled_ranks.md) ranks calibration and audit scores together and computes exact power for the same nonlinear shifts. The [randomized-component Tippett comparison](r6_tippett.md) compares three rules at 5% marginal size over the original count-preserving layouts.

## Conditional risk and stationary dependence

[Conditional risk](conditional.csv) enumerates the rejection fraction at every possible miss total. It then averages those fractions using binomial weights for an already fixed threshold with i.i.d. misses. The same code recovers the nonrandomized marginal size exactly when averaging with the beta-binomial count law. For example, the product rejection rate in this design ranges from **3.14%** at a 10% miss probability to **21.44%** at 20%. This is an exact calculation for the stated conditional model.

[Dependence stress](dependence.csv) simulates a stationary Gaussian AR(1) trajectory across calibration and audit, using absolute values as scores. Marginal score distributions stay fixed when the serial parameter changes. At $\phi=0$ the product alarm rate is **4.83%** (Monte Carlo SE **0.15** percentage points). At $\phi=0.6$ it is **21.25%** (SE **0.29** points). These are simulated alarm rates under different score laws. Joint exchangeability fails for the serially dependent alternatives. The result demonstrates how dependence alone can produce an alarm without a change in the marginal score law.

The [split dependence and ordering study](r4_dependence.md) independently varies the transitions within calibration, across the boundary and within the audit batch. It also gives an exact sorting counterexample with marginally unchanged miss counts.

The [fixed-horizon study](r3_reuse.md) calculates the probability of any alarm when a common calibration cutoff is reused over a prespecified horizon. Its pooled-rank guarantee uses joint exchangeability and a single independent uniform ordering within ties.

## Recorded observations

The [routine chronological replay](weather.md) uses a frozen season-only regression and calendar. It reports misses against closed intervals, explores unknown labels from missing source observations, and measures adjacent-day residual correlation. The [event-selected replay](weather_event.md) illustrates a local cluster and anchors its time window to an official event report. Both replays are retrospective and their p-values are descriptive. [Official source and licence](weather_data.md) · [Prospective protocol draft](weather_prospective.md)

## Rebuild

Run `make all` from the repository root to regenerate this directory's deterministic evidence and the static browser tables. The fixed archive can be rebuilt from official files with the pinned [download manifest](weather_manifest.json). Benchmark timing and memory depend on the current machine. Fresh benchmark reports go to `_build/`. An independent R calculation is available through `make reference-r`.
