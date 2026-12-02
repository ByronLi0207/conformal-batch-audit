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
    total = plan.batch_size * batches
    masses = _beta_binomial_mass(plan.n_calibration, plan.rank, total)
    return tuple(mass / comb(total, k) for k, mass in enumerate(masses))


def shared_risk(nonreject: tuple[int, ...], batches: int,
                integrals: tuple[Fraction, ...]) -> Fraction:
    """Integrate the B-batch no-alarm polynomial over the shared cutoff."""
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
    return {
        "design": {"n_calibration": plan.n_calibration, "rank": plan.rank,
                   "batch_size": plan.batch_size, "windows": plan.windows},
        "nominal_level": str(LEVEL),
        "single_batch_size": probability(single),
        "horizons": rows,
    }


def render(data: dict) -> str:
    design = data["design"]
    level = float(Fraction(data["nominal_level"]))
    lines = [
        "# False alarms across batches that reuse calibration",
        "",
        f"Use the same rank-{design['rank']} cutoff from {design['n_calibration']} calibration scores "
        f"to assess successive batches of {design['batch_size']} scores, with scan widths "
        f"{' and '.join(map(str, design['windows']))}. All calibration and audit scores are drawn "
        "independently from one continuous distribution. Batch boundaries and the total number of looks "
        "are fixed before the data. The calculation averages over new calibration samples.",
        "",
        f"| Batches | Shared calibration at {level:.0%} per batch | Fresh calibration at {level:.0%} per batch "
        f"| Product p-value cutoff for {level:.0%} overall | Attained shared-calibration risk |",
        "| ---: | ---: | ---: | ---: | ---: |",
    ]
    for row in data["horizons"]:
        lines.append(f"| {row['batches']} | {row['shared_cutoff_risk']['value']:.2%} "
                     f"| {row['fresh_calibration_risk']['value']:.2%} "
                     f"| {row['planned_product_cutoff']['value']:.8g} "
                     f"| {row['planned_shared_risk']['value']:.2%} |")
    lines += [
        "",
        "Given the cutoff's true miss probability $u$, batch alarms are independent. Let $c_k$ be "
        "the number of binary words with $k$ misses for which the product p-value exceeds the given "
        "per-batch cutoff. The probability of no alarm across $B$ batches is the expectation of "
        r"$(\sum_k c_k u^k(1-u)^{m-k})^B$ over the beta law of $u$. Integer coefficient convolution "
        "and beta moments evaluate this probability exactly. The planned cutoff is the largest "
        "attainable product p-value whose integrated chance of at least one alarm meets the overall "
        "level.",
        "",
        "Shared calibration couples the alarm risks. At the same per-batch cutoff, convexity of "
        "the power of the conditional no-alarm probability makes the shared-calibration chance of "
        "any alarm at most the fresh-calibration chance. The calculation applies to a fixed horizon "
        "and i.i.d. continuous scores. Serial dependence, adaptive horizons and changes in the score "
        "rule require their own analyses. Prospective deployment would require an advance protocol "
        "and subsequently observed outcomes.",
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
