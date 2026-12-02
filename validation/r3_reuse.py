"""Exact multi-batch false-alarm probabilities when one calibration is reused."""

import argparse
from fractions import Fraction
import json
from math import comb
from pathlib import Path

from conformal_batch_audit import AuditPlan, ExactAudit
from conformal_batch_audit.core import _beta_binomial_mass


HERE = Path(__file__).resolve().parent
LEVEL = Fraction(1, 20)
HORIZONS = (1, 2, 5, 10)


def safe_word_counts(audit: ExactAudit, cutoff: Fraction) -> tuple[int, ...]:
    """Count words that do not alarm at each fixed miss total."""
    cdf = audit.joint_tails["product"]
    counts = []
    for k, scan_row in enumerate(audit.scan_tails):
        crossing = max((tail for tail in scan_row.values()
                        if cdf[audit.count_tails[k] * tail] <= cutoff), default=Fraction(0))
        nonreject = (1 - crossing) * comb(audit.plan.batch_size, k)
        assert nonreject.denominator == 1
        counts.append(nonreject.numerator)
    return tuple(counts)


def beta_integrals(plan: AuditPlan, batches: int) -> tuple[Fraction, ...]:
    """Return the pooled rank probability per word at each possible miss count."""
    total = plan.batch_size * batches
    masses = _beta_binomial_mass(plan.n_calibration, plan.rank, total)
    return tuple(mass / comb(total, k) for k, mass in enumerate(masses))


def shared_risk(nonreject: tuple[int, ...], batches: int,
                integrals: tuple[Fraction, ...]) -> Fraction:
    """Weight the no-alarm word counts by their pooled rank probabilities."""
    if batches < 1 or not nonreject or len(integrals) != 1 + batches * (len(nonreject) - 1):
        raise ValueError("beta moments must match the batch size and horizon")
    coefficients = [1]
    for _ in range(batches):
        product = [0] * (len(coefficients) + len(nonreject) - 1)
        for i, left in enumerate(coefficients):
            for j, right in enumerate(nonreject):
                product[i + j] += left * right
        coefficients = product
    return 1 - sum(c * moment for c, moment in zip(coefficients, integrals))


def planned_cutoff(audit: ExactAudit, batches: int, target: Fraction,
                   integrals: tuple[Fraction, ...]) -> tuple[Fraction, Fraction]:
    levels = [Fraction(0), *sorted(set(audit.joint_tails["product"].values()))]
    lower, upper = 0, len(levels)
    best_risk = Fraction(0)
    while lower + 1 < upper:
        middle = (lower + upper) // 2
        risk = shared_risk(safe_word_counts(audit, levels[middle]), batches, integrals)
        if risk <= target:
            lower, best_risk = middle, risk
        else:
            upper = middle
    return levels[lower], best_risk


def probability(value: Fraction) -> dict:
    return {"exact": str(value), "value": float(value)}


def results() -> dict:
    plan = AuditPlan(39, 36, 40, (4, 7))
    audit = ExactAudit(plan)
    nonreject = safe_word_counts(audit, LEVEL)
    single = audit.null_size("product", LEVEL)
    rows = []
    for batches in HORIZONS:
        integrals = beta_integrals(plan, batches)
        reused = shared_risk(nonreject, batches, integrals)
        fresh = 1 - (1 - single) ** batches
        cutoff, adjusted = planned_cutoff(audit, batches, LEVEL, integrals)
        assert adjusted <= LEVEL and reused <= fresh
        rows.append({
            "batches": batches,
            "shared_cutoff_risk": probability(reused),
            "fresh_calibration_risk": probability(fresh),
            "planned_product_cutoff": probability(cutoff),
            "planned_shared_risk": probability(adjusted),
        })
    ten_batches = rows[-1]
    cutoff_data = ten_batches["planned_product_cutoff"]
    rounded = format(cutoff_data["value"], ".8g")
    horizon = ten_batches["batches"]
    cutoff = Fraction(cutoff_data["exact"])
    integrals = beta_integrals(plan, horizon)
    rounded_risk = shared_risk(safe_word_counts(audit, Fraction(rounded)), horizon, integrals)
    independent_risk = 1 - (1 - audit.null_size("product", cutoff)) ** horizon
    return {
        "design": {"n_calibration": plan.n_calibration, "rank": plan.rank,
                   "batch_size": plan.batch_size, "windows": plan.windows},
        "nominal_level": str(LEVEL),
        "single_batch_size": probability(single),
        "horizons": rows,
        "ten_batch_counterexample": {
            "rounded_cutoff": rounded,
            "rounded_cutoff_risk": probability(rounded_risk),
            "independent_all_tied_risk": probability(independent_risk),
        },
    }


def render(data: dict) -> str:
    design = data["design"]
    level = float(Fraction(data["nominal_level"]))
    examples = data["ten_batch_counterexample"]
    boundary = data["horizons"][-1]["planned_product_cutoff"]["exact"]
    lines = [
        "# False alarms across batches that reuse calibration",
        "",
        f"Use the same rank-{design['rank']} cutoff from {design['n_calibration']} calibration scores "
        f"to assess successive batches of {design['batch_size']} scores, with scan widths "
        f"{' and '.join(map(str, design['windows']))}. Freeze the horizon, batch boundaries and row "
        "order. The shared-calibration calculation assumes joint exchangeability of the scores in "
        "those ordered positions and a single independent uniform ordering within pooled ties. "
        "The fresh-calibration column assumes independent calibration and audit repetitions.",
        "",
        f"| Batches | Shared calibration at {level:.0%} per batch | Fresh calibration at {level:.0%} per batch "
        f"| Exact product p-value cutoff for {level:.0%} overall | Attained shared-calibration risk |",
        "| ---: | ---: | ---: | ---: | ---: |",
    ]
    for row in data["horizons"]:
        lines.append(f"| {row['batches']} | {row['shared_cutoff_risk']['value']:.2%} "
                     f"| {row['fresh_calibration_risk']['value']:.2%} "
                     f"| `{row['planned_product_cutoff']['exact']}` "
                     f"| {row['planned_shared_risk']['value']:.2%} |")
    lines += [
        "",
        "Joint exchangeability gives uniform ranks after assigning a uniform order to each pooled "
        "tie group. The calculation of misses only needs the draw for the cutoff tie group. The total "
        "miss count across the audit batches has the same beta-binomial law as one batch of the "
        r"same pooled length. Conditional on $K$ misses, every placement among the $Bm$ audit positions "
        r"has probability $1/\binom{Bm}{K}$. Let $c_k$ count words with $k$ misses for which the product "
        r"p-value exceeds the per-batch cutoff. The coefficient of $z^K$ in $(\sum_k c_kz^k)^B$ "
        "counts pooled words with no alarms. Weight the coefficients by the corresponding pooled rank "
        "probabilities. The largest eligible product p-value gives a planned cutoff with an overall "
        "risk at or below the target.",
        "",
        "For i.i.d. continuous scores these pooled weights are also the beta moments "
        "of the conditional miss probability. Convexity of the conditional probability of no alarms "
        "raised to the number of batches gives a shared-calibration risk at most the independent "
        "fresh-calibration risk at the same per-batch cutoff.",
        "",
        f"Copy the threshold as an exact fraction. At the ten-batch boundary, `{boundary}` "
        f"attains {data['horizons'][-1]['planned_shared_risk']['value']:.2%}. The former rounded "
        f"display `{examples['rounded_cutoff']}` falls below that attainable p-value and gives "
        f"{examples['rounded_cutoff_risk']['value']:.2%}.",
        "",
        "When all scores tie, independently rerandomizing the cutoff tie within each batch gives "
        f"{examples['independent_all_tied_risk']['value']:.2%} probability of any alert at the exact "
        "ten-batch boundary. Each batch attains the cutoff exactly, and the independently drawn tie "
        "orders make its alerts independent. Use one pooled ordering to implement the shared rank law.",
        "",
        "```python",
        "from fractions import Fraction",
        "",
        "from conformal_batch_audit import AuditPlan, ExactAudit, score_horizon",
        "",
        f"plan = AuditPlan({design['n_calibration']}, {design['rank']}, "
        f"{design['batch_size']}, {tuple(design['windows'])!r})",
        "audit = ExactAudit(plan)",
        f'cutoff = Fraction("{boundary}")',
        f"scored = score_horizon(calibration_scores, audit_batches, plan, horizon={HORIZONS[-1]})",
        "alarms = tuple(audit.evaluate(word).p_product <= cutoff for word in scored.misses)",
        "```",
        "",
        "Provide the complete ordered horizon to the scorer and draw its common tie ordering independently "
        "of the data. For a replay, use its returned tie code with the same ordered data. Serial "
        "dependence, adaptive horizons and changes in the score rule can violate the assumptions. "
        "Prospective deployment would require an advance protocol and subsequently observed outcomes.",
        "",
        "[Exact fractions and design](r3_reuse.json) · [Method derivation](../paper/method.md)",
        "",
    ]
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="verify without writing")
    args = parser.parse_args()
    data = results()
    for name, payload in (("r3_reuse.json", json.dumps(data, indent=2) + "\n"),
                          ("r3_reuse.md", render(data))):
        path = HERE / name
        if args.check:
            if path.read_text(encoding="utf-8") != payload:
                parser.error(f"{name} has changed")
        else:
            path.write_text(payload, encoding="utf-8")
    last = data["horizons"][-1]
    print(f"Calibration reuse: {last['batches']} batches, "
          f"{last['shared_cutoff_risk']['value']:.6%} risk at the ordinary cutoff, "
          f"{last['planned_shared_risk']['value']:.6%} risk at the planned cutoff.")


if __name__ == "__main__":
    main()
