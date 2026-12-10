# Plan files, input format and JSON output

Fit and freeze the score rule, window widths, batch length and ordering rule before examining outcomes. Use separate UTF-8 CSVs with a `score` header and finite ASCII decimal values. Scientific notation and quoted thousands grouping are accepted. Larger scores indicate poorer conformity. File order defines the audit order. A prespecified sort on a variable related to the scores can break exchangeability in that order. [Exact sorting counterexample](../validation/r4_dependence.md#exact-risk-after-sorting)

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

If equality at the cutoff always means covered, create the plan with `--closed` or use `score_closed_batch(audit, calibration_scores, audit_scores)` in Python. The closed audit returns the literal misses, a conservative count p-value and a conservative product p-value bound. It finds the exact maximum p-value over all compatible tie completions by checking window feasibility at each possible miss total. The CLI leaves the attained null size field null in closed mode and rejects replay seeds. [Proof and exact examples](../paper/method.md#closed-endpoints)
