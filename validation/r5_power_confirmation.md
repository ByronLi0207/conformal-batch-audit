# Simultaneous uncertainty and independent power confirmation

The original matched-size power grid compares product and minimum fusion over 36 localized-burst cells with 20,000 paired repetitions per cell. The two cases below were selected for the largest positive and negative differences in that grid.

For a cell, each paired decision difference lies in $[-1,1]$. With $M$ cells, $N$ repetitions per cell and error probability $\delta$, use radius $\sqrt{2\log(2M/\delta)/N}$. Hoeffding's bound and a union bound give simultaneous 95% coverage over the full search grid with radius 2.70 percentage points. Shared draws across cells are compatible with this bound. The simultaneous intervals cover the two selected contrasts as well as every other cell in the search.

The independent confirmation uses 20,000 fresh trials per selected cell. Product and minimum use common inputs and boundary uniforms within each confirmation trial. The confirmation seeds are recorded in the evidence. All table entries are percentage points, and the confirmation intervals are pointwise Monte Carlo intervals for the cells selected from the original data.

| Selected case | Original estimate | Original simultaneous interval | Independent estimate | Independent 95% interval |
| --- | ---: | ---: | ---: | ---: |
| Width 12, shift 0.40, background 0.00 | +10.45 | +7.75 to +13.14 | +9.77 | +9.24 to +10.30 |
| Width 2, shift 0.40, background 0.10 | -4.98 | -7.68 to -2.28 | -5.20 | -5.63 to -4.76 |

The intervals quantify uncertainty from Monte Carlo sampling under the specified score laws. Prospective power depends on the event and score distributions at deployment.

[Exact settings and simulation summaries](r5_power_confirmation.json) · [Original study](study.json)
