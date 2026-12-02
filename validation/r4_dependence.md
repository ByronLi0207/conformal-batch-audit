# Ordering and dependence stress

The reference design uses 39 calibration scores, rank 36, 40 audit positions and scan widths 4, 7.

## Exact risk after sorting

Draw independent continuous scores. Give each audit row a covariate, available when ordering the audit, that equals its eventual score. Sort the audit rows by this covariate. At every miss count, the misses now form one run at the end. Average the decision for that word over the original beta-binomial miss-count law.

At the ordinary 5% cutoff, the exact product alarm probability rises from 4.81% to 67.46%. The exact count alarm probability is 3.67% with either ordering. The ordering rule can be fixed ahead of time even when it induces a nonexchangeable sequence. Any inference using the placement of misses requires a valid model for those ordered scores.

## Separate transitions in a Gaussian stress study

Start the latent signed process at a standard normal draw. Each transition multiplies the preceding value by its coefficient and adds a new standard normal innovation scaled by the square root of one minus the squared coefficient. The scores are absolute values, so every scenario has the same marginal score distribution. The three coefficients govern calibration-internal transitions, the link between the last calibration score and the first audit score, and audit-internal transitions, respectively.

Each scenario uses 20,000 trials. The 2026120202 seed pairs Gaussian innovations across scenarios and the 2026120203 seed pairs boundary uniforms across scenarios and rules. The ordinary columns apply the nominal p-value cutoff. The randomized columns give both rules exactly 5% size under the independent reference law. Parentheses are Monte Carlo standard errors in percentage points. JSON also records paired changes and standard errors against the independent case. The all-zero and all-0.6 ordinary rows reuse the original study's innovation stream and reproduce its estimates. The split-transition scenarios extend that paired simulation.

| Calibration | Boundary | Audit | Ordinary product | Ordinary count | Matched product | Matched count |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 0 | 0 | 0 | 4.83% (0.15) | 3.47% (0.13) | 4.93% (0.15) | 4.87% (0.15) |
| 0 | 0 | 0.6 | 19.53% (0.28) | 5.62% (0.16) | 19.68% (0.28) | 7.11% (0.18) |
| 0 | 0.6 | 0 | 4.81% (0.15) | 3.48% (0.13) | 4.98% (0.15) | 4.88% (0.15) |
| 0 | 0.6 | 0.6 | 19.47% (0.28) | 5.71% (0.16) | 19.62% (0.28) | 7.21% (0.18) |
| 0.6 | 0 | 0 | 7.16% (0.18) | 6.49% (0.17) | 7.41% (0.19) | 8.23% (0.19) |
| 0.6 | 0 | 0.6 | 21.32% (0.29) | 8.48% (0.20) | 21.55% (0.29) | 10.39% (0.22) |
| 0.6 | 0.6 | 0 | 7.21% (0.18) | 6.44% (0.17) | 7.44% (0.19) | 8.14% (0.19) |
| 0.6 | 0.6 | 0.6 | 21.25% (0.29) | 8.39% (0.20) | 21.47% (0.29) | 10.29% (0.21) |

These scenarios examine sensitivity to specified departures from independence. Audit-side dependence permits clustering directly, calibration-side dependence can change cutoff variability, and the boundary link can couple the cutoff to early audit scores. With dependence confined to calibration, the audit positions remain exchangeable conditional on the cutoff and count. The count component still uses the calibration distribution, so its marginal alarm rate can change. The reported rates are simulation outcomes for these transition settings.

[Exact sorting calculation, simulated risks and paired errors](r4_dependence.json)
