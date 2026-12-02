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

The audit reports the numerical cutoff, the five p-values, and the strongest descriptive window. Swap in [the dispersed batch](examples/dispersed.csv) to see the same miss count with a different decision. [Exact evidence and example output](validation/exact.json)

## Audit design and score input

Fit and freeze a score rule before collecting calibration and audit scores. Freeze the order and length of one completed audit batch and choose window sizes before examining the ordered outcomes. Use separate CSVs with a numeric `score` header and finite values. Larger scores indicate poorer conformity. The file order defines the audit order.

```sh
uv run --locked conformal-batch-audit plan --n-calibration 39 --rank 36 \
  --batch-size 40 --windows 4,7 --alpha 0.05 > audit-plan.json
uv run --locked conformal-batch-audit audit --plan audit-plan.json \
  --calibration examples/calibration.csv --batch examples/clustered.csv --json
```

The plan freezes sizes and evaluation settings. The audit checks both file lengths against it. The rank is one-based and must refer to a finite calibration order statistic. The diagnostic level is a separate setting from the prediction coverage target. For a conventional split-conformal level $1-\alpha_{\rm pred}$, the candidate rank is $\lceil(n+1)(1-\alpha_{\rm pred})\rceil$. A rank of $n+1$ calls for a different, unbounded prediction set.

If audit scores tie the cutoff, the command draws a uniform tie permutation and reports a replay code. Use the matching tie convention when treating these randomized score comparisons as prediction misses. To replay the exact difference between tied hits and misses, put the reported `tie_seed_used` into the saved plan's `tie_seed` field and retain the same input rows. Fraction strings in the JSON preserve exact probabilities. The alarm comparison uses the fraction before rounding.

For Python use, create an `AuditPlan`, build `ExactAudit(plan)` once, and pass an ordered binary word to `evaluate`. Use `score_batch(calibration_scores, audit_scores, plan.rank)` to construct the word from scores. The result reports exact `Fraction` values and one-based inclusive window coordinates. The same null table can be reused to evaluate hypothetical sequences for the same design. Review the guarantee below before using the result to make multiple operational decisions.

## Exact null distributions

Let $K$ be the number of misses among $m$ audit observations sharing the $q$-th smallest of $n$ calibration scores. Under joint exchangeability and independent random tie breaking,

$$
K\sim\operatorname{BetaBinomial}(m,n+1-q,q).
$$

Denote its upper tail by $A(K)$. Given $K=k$, miss locations are uniform among the $\binom{m}{k}$ placements. The scan takes the smallest local hypergeometric tail across all planned windows and calculates its conditional tail $C$ by counting valid placements, accounting for overlapping windows. The product rule uses the exact lower tail of $A(K)C$ under the shared null. A second joint rule calibrates $\min\{A(K),C\}$ against the same count and placement laws. [Full derivation and tie convention](paper/method.md)

## Validation against enumeration and simulation

- **Exact correctness.** A separate rank-and-word enumeration checks both components and both joint rules. The closed-form scan for the clustered example, the beta-binomial mixture, and base R checks of the count and hypergeometric probabilities provide additional references. [Exact evidence](validation/exact.json) · [R comparison](validation/reference-r.txt)
- **When each rule helps.** The paired power study gives all four valid rules the same exact randomized size. Against the minimum rule, the product gains **10.45 percentage points** for the widest strong burst with zero background shift, and loses **4.98 points** for a strong short burst with the largest background shift in the grid. The count rule leads under the largest pure global shift, and the placement scan leads when the miss count is held fixed and positions are clustered. [Power figure, paired intervals, and design](validation/README.md)
- **A fixed deployment cutoff.** The fixed-threshold conditional alarm probability depends on the actual miss probability. With the same worked design and independent misses, the product alarm rate is **3.14%** at a true miss probability of **10%** and **21.44%** at **20%**. Stationary serial dependence can also make the alarm much more frequent with the same score marginals. [Conditional and serial-dependence calculations](validation/README.md)
- **Public weather replays.** A routine chronological batch shows how two source gaps are handled. In a separate event-selected replay, four consecutive misses are concentrated in one short window despite **90%** coverage over the batch. Both reports show observed values, frozen intervals and follow-up actions. [Routine replay](validation/weather.md) · [Event replay](validation/weather_event.md) · [Data provenance](validation/weather_data.md)
- **Scale and the browser.** The [scale report](validation/benchmark.md) measures full setup, warm audit latency and resident memory. [Browser parity](validation/browser_parity.json) checks **277** sequences and **1,385** exact p-values against Python. The page under [docs](docs/index.html) is static and has no runtime server or data fetch.

## Interpretation and limitations

At a planned one-time audit, retain the count and scan components to guide follow-up. For a low count p-value, inspect broader coverage or score shifts. For a low scan p-value, inspect outcomes, inputs and operating changes in the highlighted interval. Interpret the window as a location to investigate, since the certified p-value concerns the entire planned scan.

The joint false-alarm guarantee averages over calibration and audit draws under joint exchangeability, including the tie permutation when applicable. With an already fixed threshold, the placement component alone has conditional validity when the ordered audit positions remain exchangeable given the cutoff and miss total. Time dependence, adaptive windows, selection between fusion rules, repeated looks and online recalibration require their own analysis. The weather examples illustrate operation with temporal dependence and their p-values are descriptive. Long scan windows incur more exact work. The measured resource boundary is in the [scale report](validation/benchmark.md).

## Related methods

The [finite-batch coverage distribution](https://arxiv.org/abs/2303.02770) supplies the shared-cutoff count law, and [conditional multiple-window scans](https://doi.org/10.1239/jap/1389370101) supply the exact placement-counting construction. [Conformal value-at-risk backtesting](https://proceedings.mlr.press/v266/retzlaff25a.html) addresses ordered coverage and clustering with time-series diagnostics. [MAPIE's permutation tests](https://mapie.readthedocs.io/en/stable/content/exchangeability-testing/theory/#offline-tests-permutation-tests) assess changes in the ordered scores. [Coverage count checks](https://github.com/h-a-forster/conformcheck) use the count law to test conformal implementations. Here the distinctive calculation is a finite-sample joint null for a **single shared-threshold batch** followed by a size-matched comparison of product and minimum fusion.

## Reproduction

Run `make all` on macOS or Linux with `uv` and Node.js available. It installs the version-locked development environment, executes the tests, regenerates the evidence, and writes fresh machine-dependent scale measurements under `_build/`. Run `make figures` to draw the README figure and [portfolio cover](docs/figures/cover.png) from the checked-in exact results. The default weather replay uses the small licensed snapshot offline. Use [the data refresh instructions](validation/weather_data.md) to verify it against the official download. With R installed, `make reference-r` reruns the independent R comparison.

## Citation and licence

Use [CITATION.cff](CITATION.cff) to cite the software. The code uses the [MIT licence](LICENSE), and the weather snapshot uses the licence listed with its [data provenance](validation/weather_data.md).
