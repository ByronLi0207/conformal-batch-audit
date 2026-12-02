# Operational and size-matched power across audit designs

The [fixed design file](r1_design.json) specifies 5 audit designs, 8 scenarios, and 12,000 replicates per design and scenario. Relative to the reference design, each change varies calibration size, batch size or the available windows. The calibration rank targets 90% marginal coverage in every design. Each trial uses the same scores, burst locations and boundary uniform across methods within that design.

The operational column uses the shipped decision rule at p ≤ 0.05. Its attained null size varies across discrete tests. The size-matched column uses exact randomized boundaries and gives each rule null size 5%. The count-preserving alternatives move an unchanged number of misses into a single contiguous run with the declared mixture probability. Count decisions are identical to their null decisions on each paired draw.

## Comparison with a longest-run baseline

Given the total K, the longest-run p-value compares the observed longest run of ones to uniformly placed misses. For a word of length m with k ones, the m−k zeros create m−k+1 runs with nonnegative lengths summing to k. Apply inclusion–exclusion to count assignments in which every run length is smaller than the observed run. This gives its exact conditional upper tail and allows matching the randomized size within each count stratum. An independent enumeration validated the tails over 510 short words. The contiguous-run alternatives are especially favorable to this baseline by design.

## Burst power and attained size

The table reports product minus minimum power, in percentage points, in the wide burst without background shift and in the short burst with background shift. Attained sizes are exact probabilities for the nonrandomized product and scan.

| Design | Calibration n | Batch m | Windows | Exact size, product / scan | Wide burst, operational / matched | Short burst with background, operational / matched |
| --- | ---: | ---: | --- | --- | --- | --- |
| reference | 39 | 40 | 4, 7 | 4.81% / 1.78% | +9.98 / +10.15 | -5.66 / -4.66 |
| small calibration | 19 | 40 | 4, 7 | 4.49% / 1.59% | +14.64 / +14.46 | +0.70 / -4.36 |
| large calibration | 99 | 40 | 4, 7 | 4.69% / 1.93% | +5.61 / +7.34 | -3.89 / -2.53 |
| long batch | 39 | 80 | 4, 7 | 4.91% / 1.70% | +14.03 / +12.01 | +1.61 / -3.47 |
| wide windows | 39 | 40 | 4, 7, 12 | 4.39% / 1.92% | +6.94 / +9.42 | -4.33 / -3.56 |

## Replay of the original pure-clustering experiment

The following values replay the original seed and its 20,000 trials with an unchanged miss total and one contiguous run. The four original matched-size rejection counts were checked against the archived power table. The matched-size interval describes paired Monte Carlo uncertainty in percentage points. For the ordinary decisions, 2 trials disagreed. The exact power difference and the finite-sample discordance bound are in the [cluster study](r2_study.md#the-original-contiguous-experiment).

| Decision | Product | Scan | Longest run | Product minus scan |
| --- | ---: | ---: | ---: | ---: |
| operational | 67.285% | 67.275% | 82.715% | +0.010 |
| size matched | 67.285% | 73.300% | 83.590% | -6.015 [-6.345, -5.685] |

The scan's matched-size advantage in this replay is sensitive to how much of its discrete null mass is used. Its operational rate is close to the product's rate. The new simulations of one contiguous run also agree with analytic power from weighting each possible miss total by its beta-binomial probability. Rankings depend on the alternatives and design. Operational differences also reflect the unequal attained sizes in the first table.

Prospective false alarms and intervention value require a separate, preregistered operational study.

[Rejection rates and Monte Carlo errors](r1_power.csv) · [Paired differences and pointwise intervals](r1_paired.csv) · [Exact attained sizes and machine-readable results](r1_study.json)

Run `uv run --locked python -B validation/r1_study.py` to regenerate the artifacts, or add `--check` to compare them without writing.
