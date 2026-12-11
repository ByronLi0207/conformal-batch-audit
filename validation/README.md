# Validation

## Recorded observations

The [routine chronological replay](weather.md) uses a frozen season-only regression and calendar. It reports misses against closed intervals, explores unknown labels from missing source observations, and measures adjacent-day residual correlation. The [event-selected replay](weather_event.md) illustrates a local cluster and anchors its time window to an official event report. Both replays are retrospective and their p-values are descriptive. [Official source and licence](weather_data.md)

## Analytic and implementation checks

- An independent enumeration checks the local and joint tails for a short design. A closed-form calculation checks the clustered example's scan. [Exact reference results](exact.json)
- A base R calculation checks 41 count masses, 41 binomial upper tails and 533 local hypergeometric tails. The maximum absolute differences were `7.49e-16`, `6.11e-16` and `3.33e-16`, respectively. [Reference cells](reference_cells.csv)
- The browser check compares exact fractions, selected windows and alarm decisions with Python. [Browser parity](browser.md)
- The closed-endpoint example evaluates both completions of one cutoff tie. Python tests use independent permutations to check cases with several ties. [Closed-endpoint example](r2_closed.json)
- The scale benchmark measures setup time, audit time and peak memory. [Scale benchmark](benchmark.md)

## Matched-size simulation

- Original power grid. [Design](design.json) · [Heatmaps](power.svg) · [Power](power.csv) · [Paired differences](paired.csv) · [Summary](study.json)
- Power across batch designs, including a longest-run baseline. [Cross-design study](r1_study.md)
- Exact and simulated power for contiguous and separated clusters. [Cluster study](r2_study.md)
- Run, likelihood and total-runs comparisons. [Run and likelihood study](r3_power.md) · [Total-runs study](r4_runs.md)

## Conditional risk and stationary dependence

- Rejection rates for a fixed threshold and independent misses are in `conditional_size` in the [study summary](study.json).
- The original serial dependence simulation is in `nonrandomized_dependence` in the [study summary](study.json). [Split dependence and ordering](r4_dependence.md)
- False-alarm rates over a fixed number of batches sharing one cutoff. [Fixed-horizon study](r3_reuse.md)

## Rebuild

Run `make test` for Python tests and `make browser-check` to check exact browser and Python agreement. Run `make reference-r` for the independent R calculation.

Run `make research-check` for the example, closed-endpoint, cluster, run, reuse, and dependence checks. Run `uv run --locked python -B validation/r1_study.py --check` for the cross-design study.

Run `make all` from a source checkout to regenerate the study reports, the optional CSV exports for conditional risk and dependence, and the static browser tables. The fixed weather archive can be rebuilt from official files with the pinned [download manifest](weather_manifest.json). Run `make benchmark` to write fresh timing and memory reports to `_build/`.
