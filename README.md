# Conformal Batch Audit: Exact inference for one split-conformal batch

![Two synthetic batches of forty predictions each have six misses. The product p-value is 0.375 for dispersed misses and 4.43e−5 for clustered misses.](docs/figures/audit-example.png)

<sub>Figure 1. Each mark denotes one prediction. Both batches have six misses.</sub>

The audit combines the number and placement of misses for one batch that shares a split-conformal cutoff. In the example, both batches cover **85%** of outcomes and the clustered batch triggers the audit. At a nominal **5%** level, the exact audit has a **4.81%** false-alarm rate and the independent-binomial rule has a **10.41%** rate under the same shared-cutoff null. Open [the interactive article](docs/index.html) in a browser to move the misses, or run the example score files below.

## Installation and example audit

Run the following commands from the repository root with Python 3.9 and [uv](https://docs.astral.sh/uv/) available.

```sh
uv sync --locked
uv run --locked conformal-batch-audit audit --plan examples/plan.json \
  --calibration examples/calibration.csv --batch examples/clustered.csv
```

The audit reports the cutoff, five p-values, and a descriptive window when the scan p-value is below one. A scan p-value of one gives a null `strongest_window` in the JSON report. Swap in the dispersed batch to see the same miss count with a different decision. [Dispersed example scores](examples/dispersed.csv) · [Exact example output](validation/exact.json)

## Audit design and score input

Fit and freeze the score rule, window widths, batch length and ordering rule before examining outcomes. Use separate CSVs with a `score` header and finite ASCII decimal values, optionally in scientific notation. Larger scores indicate poorer conformity. File order defines the audit order. A prespecified sort on a variable related to the scores can break exchangeability in that order. [Exact sorting counterexample](validation/r4_dependence.md#exact-risk-after-sorting)

```sh
uv run --locked conformal-batch-audit plan --n-calibration 39 --rank 36 \
  --batch-size 40 --windows 4,7 --alpha 0.05 \
  --calibration examples/calibration.csv --batch examples/clustered.csv > audit-plan.json
uv run --locked conformal-batch-audit audit --plan audit-plan.json \
  --calibration examples/calibration.csv --batch examples/clustered.csv --json
```

The plan freezes sizes and evaluation settings. The CLI checks the exact scan workspace before writing it. Supplying both input paths adds `input_sha256` to the plan, binding the complete bytes of the assembled files, including row order and line endings. The audit verifies those bytes before evaluation, rejects repeated JSON keys and checks both score counts. Keep the original design and order rule fixed when attaching fingerprints. To create a design-only plan, omit both paths.

New plans record the analysis mode and alarm rule. Add `--closed` to the `plan` command to count cutoff ties as covered, or `--alarm-rule count` to use the count p-value for the decision. The defaults are randomized ties and product fusion. The report identifies the decision rule and labels the other p-values as diagnostics. For machine use, `alert` and `exact_alarm_size` describe the chosen rule in a new plan.

Record the output of `shasum -a 256 audit-plan.json` in a separate study record when freezing the plan. Supply its digest as `audit --plan-sha256 DIGEST`. This checks the analysis mode, alarm rule, alpha and any input hashes before scoring. Regenerate older plans with the chosen settings before requiring this check. Existing unverified example plans retain their original behavior.

The rank is one-based and refers to a finite calibration order statistic. The diagnostic level is distinct from the prediction coverage target. For a split-conformal level $1-\alpha_{\rm pred}$, the candidate rank is $\lceil(n+1)(1-\alpha_{\rm pred})\rceil$. A rank of $n+1$ calls for an unbounded prediction set.

The CLI compares CSV scores in their exact decimal order. A cutoff that cannot round-trip as a JSON number is returned as a decimal string. Under the default tie handling, the CLI draws an independent uniform tie permutation when audit scores tie the cutoff. Copy the quoted hexadecimal `tie_seed_used` into the plan's `tie_seed` field to replay that ordering on the same rows. A supplied code produces `tie_mode: "replay"` and a null `exact_alarm_size` in new plans. Product-rule reports also expose the legacy `exact_product_size` field. The size guarantee averages over independent tie draws.

In JSON, `exact` stores the rational used in the alarm comparison. Ordinary rational strings use decimal integers. A very large rational uses hexadecimal integer components and declares `exact_encoding: "hex"` next to `exact`. Size fields similarly use `exact_alarm_size_encoding` or `exact_product_size_encoding`. The `alpha` field accepts exact fractions and can store a larger one as a self-identifying `0xNUM/0xDEN` string. When a positive p-value rounds to zero in binary64, the JSON gives a null `value` and a nonzero decimal `scientific` string. The text report shows the exact decision p-value if its usual display would change the apparent comparison with alpha.

For Python use, create an `AuditPlan`, build `ExactAudit(plan)` once, and pass an ordered binary word to `evaluate`. Use `score_batch(calibration_scores, audit_scores, plan)` to construct that word while checking both score counts against the same plan. The integer `rank=` form supports standalone scoring and checks the rank against the supplied calibration scores. The result reports exact `Fraction` values and one-based inclusive window coordinates. Reuse the null table for words from the same design. Build a fresh audit if the plan changes.

If equality at the cutoff always means covered, create the plan with `--closed` or use `score_closed_batch(audit, calibration_scores, audit_scores)` in Python. The closed audit returns the literal misses, a conservative count p-value and a conservative product p-value bound. It finds the exact maximum p-value over all compatible tie completions by checking window feasibility at each possible miss total. The CLI leaves the attained null size field null in closed mode and rejects replay seeds. [Proof and exact examples](paper/method.md#closed-endpoints)

## Exact null distributions

Let $K$ be the number of misses among $m$ audit observations sharing the $q$-th smallest of $n$ calibration scores. Under joint exchangeability and independent random tie breaking,

$$
K\sim\operatorname{BetaBinomial}(m,n+1-q,q).
$$

Denote its upper tail by $A(K)$. Given $K=k$, miss locations are uniform among the $\binom{m}{k}$ placements. The scan takes the smallest local hypergeometric tail across all planned windows and calculates its conditional tail $C$ by counting valid placements, accounting for overlapping windows. The product rule uses the exact lower tail of $A(K)C$ under the shared null. A second joint rule calibrates $\min\{A(K),C\}$ against the same count and placement laws. [Full derivation and tie convention](paper/method.md)

## Validation against enumeration and simulation

- **Exact correctness.** A separate rank-and-word enumeration checks both components and both joint rules. The closed-form scan for the clustered example, the beta-binomial mixture, and base R checks of the count and hypergeometric probabilities provide additional references. [Exact evidence](validation/exact.json) · [R comparison](validation/reference-r.txt)
- **Simulated power.** In the original grid at exact matched size, the largest product-minus-minimum differences are **+10.45** and **−4.98 percentage points**. Across the burst grid, the simultaneous 95% Monte Carlo intervals for those contrasts are **+7.75 to +13.14** and **−7.68 to −2.28** points. Independently simulated confirmation estimates are **+9.77** and **−5.20** points. The ordinary product and minimum powers in the original two cells are **62.1% and 51.9%**, then **33.0% and 39.2%**. [Independent confirmation and simultaneous intervals](validation/r5_power_confirmation.md) · [Original grid](validation/README.md)
- **Exact power by cluster shape.** Under the count-preserving contiguous-cluster alternative, ordinary product and scan power differ by **0.00666 percentage points**. At 5% matched marginal size, the longest-run test has **82.85%** power for one run and **48.81%** with one intervening covered prediction. Product power is **67.46%** in both cases. A second design uses a nonlinear score shift and a likelihood benchmark for a prespecified contiguous-shift model. [Exact cluster comparisons](validation/r2_study.md) · [Marginal run and likelihood comparisons](validation/r3_power.md)
- **Additional matched-size comparators.** For one count-preserving run, randomized-component Tippett has **70.56%** power and product has **67.46%**. When the runs are farther apart, product has **16.58%** and Tippett has **14.91%**. In the separate nonlinear one-block example, the pooled-rank scan has **18.22%** exact power and product has **17.36%**, both at 5% size. [Randomized Tippett](validation/r6_tippett.md) · [Pooled-rank scan](validation/r6_pooled_ranks.md)
- **A fixed deployment cutoff.** The fixed-threshold conditional alarm probability depends on the actual miss probability. With the same worked design and independent misses, the product alarm rate is **3.14%** at a true miss probability of **10%** and **21.44%** at **20%**. Stationary serial dependence can also make the alarm much more frequent with the same score marginals. [Conditional and serial-dependence calculations](validation/README.md)
- **Public weather replays.** A routine chronological batch shows how two source gaps are handled. In a separate event-selected replay, four consecutive misses are concentrated in one short window despite **90%** coverage over the batch. Both reports show observed values, frozen intervals and follow-up actions. [Routine replay](validation/weather.md) · [Event replay](validation/weather_event.md) · [Data provenance](validation/weather_data.md)
- **Scale and the browser.** The [scale report](validation/benchmark.md) measures full setup, warm audit latency and resident memory. [Browser parity](validation/browser_parity.json) checks **277** sequences and **1,385** exact p-values against Python. The page under [docs](docs/index.html) is static and has no runtime server or data fetch.

## Interpretation and limitations

Choose the alarm rule before examining audit outcomes. Use the count when the action depends on total misses or must strengthen with every additional miss. Use product fusion when both excess misses and a local burst matter and the planned ordering supports placement inference. For a specific pattern such as interrupted clusters, compare a prespecified pattern test at the same null size before deployment. The CLI's default alarm uses the product rule. Interpret a reported window as a location to investigate. [Selection and limitations](paper/method.md#prespecifying-the-quantity-to-monitor)

An additional miss can raise the joint p-value. The scan is recalibrated against the new total even when the strongest window stays the same. In the worked reversal, adding position 40 moves the product p-value from **0.04815 to 0.10959**. The count-only rule is monotone in the number of misses. [Reversal and component values](validation/r1_examples.json)

The joint false-alarm guarantee averages over calibration and audit draws under joint exchangeability, including the tie permutation when applicable. With an already fixed threshold, the placement component alone has conditional validity when the ordered audit positions remain exchangeable given the cutoff and miss total. Time dependence, adaptive windows, selection between fusion rules, repeated looks and online recalibration require their own analysis. The weather examples illustrate operation with temporal dependence and their p-values are descriptive. Long scan windows incur more exact work. The measured resource boundary is in the [scale report](validation/benchmark.md).

For ten prespecified batches that reuse calibration, joint exchangeability of all ordered scores and one shared uniform order for cutoff ties give **30.51%** probability of any false alarm at the usual per-batch level. The exact per-batch cutoff `63827324203277/10241705193689200` gives **4.95%** overall for that design. Use `calibrate_horizon(audit, horizon=10)` before observing the batches. Once the complete horizon arrives, use `score_horizon` to score every batch with a common tie order. [Fixed-horizon calculation and example](validation/r3_reuse.md)

## Related methods

The [finite-batch coverage distribution](https://arxiv.org/abs/2303.02770) supplies the shared-cutoff count law, and [conditional multiple-window scans](https://doi.org/10.1239/jap/1389370101) supply the exact placement-counting construction. [Conformal value-at-risk backtesting](https://proceedings.mlr.press/v266/retzlaff25a.html) addresses ordered coverage and clustering with time-series diagnostics. [MAPIE's permutation tests](https://mapie.readthedocs.io/en/stable/content/exchangeability-testing/theory/#offline-tests-permutation-tests) assess changes in the ordered scores. [Coverage count checks](https://github.com/h-a-forster/conformcheck) use the count law to test conformal implementations. Here the distinctive calculation is a finite-sample joint null for a **single shared-threshold batch** followed by a size-matched comparison of product and minimum fusion.

## Reproduction

Run `make all` on macOS or Linux with `uv` and Node.js available. It installs the version-locked development environment, executes the tests, regenerates the evidence, and writes fresh machine-dependent scale measurements under `_build/`. Run `make figures` to draw the README figure and portfolio cover. The weather replay uses the bundled licensed snapshot offline. With R installed, `make reference-r` reruns the independent R comparison. The verification workflow runs `make test` on Python 3.9, 3.11, 3.12 and 3.13 when enabled in a hosted checkout. [Portfolio cover](docs/figures/cover.png) · [Data refresh instructions](validation/weather_data.md) · [Verification workflow](.github/workflows/verify.yml)

## Citation and licence

Use [CITATION.cff](CITATION.cff) to cite the software. The code uses the [MIT licence](LICENSE), and the weather snapshot uses the licence listed with its [data provenance](validation/weather_data.md).
