# Browser parity

The browser agrees with the Python package on 1,385 exact p-values over 277 batches. The reference checks compare the count, scan, product and minimum tests against independent enumeration. [Browser parity report](browser_parity.json)

The table gives the exact false-alarm probabilities at the 5% nominal cutoff for the example design. Percentages are rounded from the fractions. [Exact reference results](exact.json)

| Test | False-alarm rate | Exact fraction |
| --- | ---: | ---: |
| Exact product | 4.81% | `56808145803/1179919953190` |
| Exact minimum | 4.67% | `1930273162509/41297198361650` |
| Count only | 3.67% | `810788632/22084063295` |
| Scan only | 1.78% | `9495479125498332531/534468506385267746600` |
| Naive binomial | 10.41% | `34315231/329612885` |

The Python package generates the page's probability tables. The browser counts misses in each window and computes exact hypergeometric tails with integers. When local tails tie, it picks the shortest window and then the earliest one. It looks up the exact conditional scan value and the combined p-values in the corresponding tables. The product decision compares fractions before rounding for display.

The fixed-seed cases cover every possible miss total. They include both demonstration batches, the all-covered and all-missed boundaries, endpoint bursts, tied windows, alternating patterns, and shuffled positions at each possible count. The Node check compares the exact count, scan, product, minimum, and binomial fractions, the selected window, and the product alarm against Python. It also verifies short-window arithmetic against hand-computable examples.

`ExactAudit.export_tables()` keeps ordinary fractions as decimal strings and uses `0x`-prefixed integers for very large numerators or denominators. This encoding can appear in keys and values. Consumers can split each string on `/`, parse the components with Python's `int(term, 0)` or JavaScript's `BigInt`, and use an implicit denominator of one for integers. The browser regenerates local tails, so its export uses `include_local_tails=False` to avoid materializing those tables. The Node regression exercises a hex key lookup and display of a finite ratio whose individual components overflow binary64.

Regenerate the tables, reference cases, and evidence from the repository root with `uv run --locked python -B validation/browser.py`. Add `--check` to verify the tracked outputs without writing them. Run `node validation/browser_check.cjs` to compare the checked-in browser code and tables against the checked-in Python references without re-running Python.

With Chrome installed, `make browser-ui` checks the presets, individual edits and narrow layouts. It verifies that a scan p-value of one leaves the window unhighlighted.
