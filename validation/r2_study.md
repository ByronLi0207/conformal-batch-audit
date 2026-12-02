# Marginal scan matching and separated clusters

The [fixed design file](r2_design.json) uses 39 calibration scores, the 36th order statistic, a batch of 40 and scan widths 4 and 7. The reference size is 5%. This addendum distinguishes two exact ways to match the scan to the product and adds clustered alternatives that hold the miss total or the score shift budget fixed.

## Two ways to match scan size

Given `K=k`, successive attainable scan p-values `s₁ < s₂ < …` are their own cumulative probabilities. The probability mass at `sⱼ` is `sⱼ − sⱼ₋₁`, starting from `s₀ = 0`. The conditional scan rejects with exact probability 5% under the uniform word law at every fixed `k`. The marginal scan weights each conditional mass by the beta-binomial probability of `K=k`, pools masses at identical p-values, and uses one cutoff for all counts. If `F` is this pooled CDF and `b` is its first support point reaching 5%, reject below `b` and reject at `b` with probability `(0.05 − F(b−)) / (F(b) − F(b−))`.

The marginal raw scan p-value cutoff is `19/130` with boundary rejection probability 24.3001%. Its integrated null rejection probability is exactly 5%. Its conditional size varies with `K` and reaches 14.35% at `K=10`. The conditional and marginal scan therefore spend their size differently despite using the same scan statistic. Product, minimum and count also use marginal boundaries. The two run baselines use conditional boundaries.

## The original contiguous experiment

The archived [paired replay](r1_paired.csv) has 2 product-only and 0 scan-only ordinary decisions in 20,000 trials. The paired estimate is +0.010 percentage points. With so few discordances, a finite-sample 95% interval for the simulation contrast follows by inverting the binomial tail for the total discordance rate. The one-sided upper bound is 0.03148 percentage points and the absolute contrast is at most the total discordance rate, giving the conservative interval [−0.03148, +0.03148] percentage points.

For a fully contiguous run, the scan maxima at widths `w` are `min(K,w)` and the run length is `K`. Integrating each ordinary decision against the beta-binomial count mass gives product power 67.46013% and scan power 67.45348%. The exact difference is **+0.00666 percentage points**. In this design the ordinary decisions differ precisely for `K ≥ 19`, when only product rejects. At exact matched size, scan power is 73.58% under conditional matching and 71.20% under marginal matching. Product power is 67.46% and longest-run power is 83.70%. The old replay used conditional matching.

| Layout | Product | Minimum | Count | Scan, conditional | Scan, marginal | Longest run | Gap-tolerant chain |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Ordinary null size | 4.815% | 4.674% | 3.671% | 1.777% | 1.777% | 1.891% | 1.148% |

The ordinary scan columns share the same decision rule `p_scan ≤ 0.05`. Every randomized comparator attains exactly 5% under the reference null.

## Exact count-preserving clusters

Draw `K` from the same beta-binomial distribution under every layout. For the two-run alternatives, divide misses as evenly as possible and assign the extra miss to the first run when `K` is odd. Use a single run when `K=1`. Shorten the specified gap if fewer than that many nonmisses are available. With fixed run widths and gap, translation inside the batch preserves the statistics, so averaging over `K` gives exact power. Count power equals its 5% size in every layout.

| Layout | Product | Minimum | Count | Scan, conditional | Scan, marginal | Longest run | Gap-tolerant chain |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| One contiguous run | 67.46% | 67.46% | 5.00% | 73.58% | 71.20% | 83.70% | 76.11% |
| Two balanced runs, one nonmiss between them | 67.46% | 67.46% | 5.00% | 73.58% | 71.20% | 42.22% | 76.11% |
| Two balanced runs, up to eight nonmisses between them | 16.58% | 13.96% | 5.00% | 19.53% | 28.27% | 42.22% | 14.50% |

The gap-tolerant chain counts misses connected by at most one intervening nonmiss. Its conditional exact tail uses a composition of `K` misses into chain sizes and an allocation of the `m−K` nonmisses to internal gaps and the two ends. Inclusion–exclusion counts the compositions with every chain below the observed size. The longest-run baseline is the version with zero allowed interior nonmisses. Exhaustive short-word enumeration checks both tail calculations.

A one-nonmiss interruption substantially reduces longest-run power while leaving gap-tolerant chain power at 76.11%. For runs separated by up to eight nonmisses, every method's power falls relative to the single-run layout or stays at its count-only level. The ranking of conditional and marginal scan reverses between the single-run and widely separated layouts.

## Equal shift budget

In 20,000 paired simulations, calibration and background scores are independent uniforms. Each shifted layout adds 0.40 to eight score draws, for a total shift of 3.20. Reusing the same shifted and unshifted scores across layouts fixes the realized miss count within that trial. Each layout starts uniformly among positions where its full span fits. Layouts share an offset draw and every comparison shares its boundary uniform. The table gives simulated rejection rates at exactly matched null size.

| Layout | Product | Minimum | Count | Scan, conditional | Scan, marginal | Longest run | Gap-tolerant chain |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| No added shift | 5.100% | 4.995% | 5.150% | 4.860% | 4.790% | 5.130% | 4.745% |
| One block of eight | 51.060% | 41.810% | 25.025% | 38.875% | 46.460% | 27.520% | 35.965% |
| Two blocks of four, gap of eight | 30.330% | 28.265% | 25.025% | 17.480% | 23.645% | 20.390% | 13.550% |
| Four blocks of two, gaps of one | 33.895% | 28.225% | 25.025% | 19.030% | 25.540% | 9.040% | 19.865% |
| Four blocks of two, gaps of eight | 17.125% | 21.080% | 25.025% | 3.780% | 5.760% | 6.105% | 3.165% |

Product power falls as the same signal moves from one block to multiple separated blocks. For four widely separated blocks, count has the highest power among the compared rules. Gap tolerance helps relative to an unbroken longest run for four blocks separated by a single position. Shifted scores can fall below the cutoff, creating further gaps in the realized word. For the single shifted block, the estimated product advantage over the marginal scan is +4.600 percentage points with paired Monte Carlo standard error 0.230 points. The largest individual-rate Monte Carlo standard error in the table is 0.353 points.

The exact calculations apply to the stated exchangeable reference null and the constructed alternatives. The simulations estimate comparative power for these synthetic score layouts. Prospective alert frequency and intervention value remain open. An operational study would register the scoring model, calibration and batch schedule, alert rule and action criteria, then evaluate false alerts in stable periods and detections against independently labeled incidents while accounting for reuse of calibration data.

[Design](r2_design.json) · [Exact rates and boundaries](r2_study.json) · [Simulated rates and paired discordances](r2_power.csv)

Run `uv run --locked python -B validation/r2_study.py` to reproduce the artifacts, or add `--check` to compare them without writing.
