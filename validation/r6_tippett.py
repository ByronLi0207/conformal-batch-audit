"""Integrate a randomized-component Tippett rule without simulation."""

import argparse
from fractions import Fraction
import json
from math import isqrt
from pathlib import Path
from typing import Sequence

from conformal_batch_audit import AuditPlan, ExactAudit

from .r2_study import ONE, ZERO, bit_word, pvalue_mass, rejection_chance, table_row


HERE = Path(__file__).resolve().parent
PLAN = AuditPlan(39, 36, 40, (4, 7))
ALPHA = Fraction(1, 20)
SCALE = 10 ** 40
PATTERNS = (
    ("contiguous", "One contiguous run", 1, 0),
    ("interrupted", "Two balanced runs, one intervening nonmiss", 2, 1),
    ("separated", "Two balanced runs, up to eight intervening nonmisses", 2, 8),
)
LABELS = {name: label for name, label, _, _ in PATTERNS}
LABELS["null"] = "Null"


def cutoff_bracket(alpha: Fraction) -> tuple[Fraction, Fraction]:
    """Rational brackets for 1 - sqrt(1 - alpha) with width at most 1/SCALE."""
    remaining = 1 - alpha
    numerator = remaining.numerator * SCALE ** 2
    floor = isqrt(numerator // remaining.denominator)
    upper = 1 - Fraction(floor, SCALE)
    lower = upper if floor ** 2 * remaining.denominator == numerator else upper - Fraction(1, SCALE)
    return lower, upper


def interval_chance(upper: Fraction, mass: Fraction, cutoff: Fraction) -> Fraction:
    return min(ONE, max(ZERO, (cutoff - upper + mass) / mass))


def tippett_chance(k: int, scan_p: Fraction, cutoff: Fraction,
                   count_tails: Sequence[Fraction], count_mass: Sequence[Fraction],
                   scan_masses: Sequence[dict[Fraction, Fraction]]) -> Fraction:
    count_chance = interval_chance(count_tails[k], count_mass[k], cutoff)
    scan_chance = interval_chance(scan_p, scan_masses[k][scan_p], cutoff)
    return count_chance + scan_chance - count_chance * scan_chance


def null_size(cutoff: Fraction, count_tails: Sequence[Fraction], count_mass: Sequence[Fraction],
              scan_masses: Sequence[dict[Fraction, Fraction]]) -> Fraction:
    return sum((
        k_mass * s_mass * tippett_chance(k, scan_p, cutoff, count_tails, count_mass, scan_masses)
        for k, k_mass in enumerate(count_mass)
        for scan_p, s_mass in scan_masses[k].items()
    ), ZERO)


def pattern_word(size: int, misses: int, runs: int, gap: int) -> tuple[int, ...]:
    pieces = min(misses, runs)
    if not pieces:
        return (0,) * size
    width, remainder = divmod(misses, pieces)
    widths = tuple(width + int(j < remainder) for j in range(pieces))
    gap = min(gap, (size - misses) // (pieces - 1)) if pieces > 1 else 0
    return bit_word([1] * misses, [0] * (size - misses), widths, gap, 0)


def comparison() -> dict:
    audit = ExactAudit(PLAN)
    count_tails, count_mass = audit.count_tails, audit.count_mass
    scan_masses = tuple(dict(pvalue_mass(row.values())) for row in audit.scan_tails)
    lower, upper = cutoff_bracket(ALPHA)
    null_lower, null_upper = (null_size(cut, count_tails, count_mass, scan_masses) for cut in (lower, upper))
    assert null_lower == lower * (2 - lower) <= ALPHA <= upper * (2 - upper) == null_upper
    product = audit.boundary("product", ALPHA)
    minimum = audit.boundary("min", ALPHA)
    power = {"null": {"product": ALPHA, "minimum": ALPHA, "tippett": (ALPHA, ALPHA)}}
    for name, _, runs, gap in PATTERNS:
        product_power = minimum_power = tippett_lower = tippett_upper = ZERO
        for k, mass in enumerate(count_mass):
            observed = audit.evaluate(pattern_word(PLAN.batch_size, k, runs, gap))
            product_power += mass * rejection_chance(observed.p_product, product)
            minimum_power += mass * rejection_chance(observed.p_min, minimum)
            tippett_lower += mass * tippett_chance(k, observed.p_scan, lower, count_tails, count_mass, scan_masses)
            tippett_upper += mass * tippett_chance(k, observed.p_scan, upper, count_tails, count_mass, scan_masses)
        power[name] = {"product": product_power, "minimum": minimum_power,
                       "tippett": (tippett_lower, tippett_upper)}

    return {"plan": {"n_calibration": PLAN.n_calibration, "rank": PLAN.rank,
                     "batch_size": PLAN.batch_size, "windows": PLAN.windows},
            "alpha": ALPHA, "tippett_cutoff_bracket": (lower, upper),
            "tippett_null_size_bracket": (null_lower, null_upper),
            "power": power}


def percent_5(rate: Fraction) -> str:
    """Round a rational percentage to five places without a float conversion."""
    places = 10 ** 5
    whole, fractional = divmod(round(100 * places * rate), places)
    return f"{whole}.{fractional:05d}%"


def render(data: dict) -> str:
    cutoff = data["tippett_cutoff_bracket"]
    rows = [
        "# Randomized-component Tippett comparison",
        "",
        "Use the original 40-position design and the same count-preserving alternatives. The null "
        "beta-binomial miss count is retained in each alternative. Conditional on that count, put "
        "the misses in the declared layout with the gap shortened when required.",
        "",
        "For an observed count $k$, draw a uniform value on the interval from the strict count "
        "upper tail to the inclusive count upper tail. For the observed scan statistic draw "
        "another uniform value on the interval from its strict to its inclusive conditional "
        "tail. The two auxiliary random draws are independent. Under the null the conditional "
        "scan draw is uniform on [0, 1] at every count and is independent of the count draw "
        "given that count. Its conditional law is constant in the count, so the two randomized "
        "tails are independent uniforms marginally.",
        "",
        "The Tippett rule rejects when their minimum is at or below $1 - \\sqrt{1-\\alpha}$. "
        f"Here that boundary is approximately {float(cutoff[1]):.12f}. The ordinary discrete "
        "count and scan p-values require their discrete joint calibration. "
        "[Independent-p-value combination](https://doi.org/10.1002/hbm.23115)",
        "",
        "For a given word the two rejection chances are the fractions of the respective "
        "uniform intervals below the boundary. Combine them by the probability of their union "
        "and integrate against the same beta-binomial law. A rational bracket for the square "
        "root gives rigorous outward bounds on the Tippett results. The product and minimum "
        "rules randomize only on their joint-test boundary. All three rules have exactly 5% "
        "marginal null size and no power estimate uses Monte Carlo sampling.",
        "",
        table_row("Layout", ["Product", "Minimum", "Randomized Tippett"]),
        table_row("---", ["---:"] * 3),
    ]
    for name, estimates in data["power"].items():
        lower, upper = estimates["tippett"]
        lower_text, upper_text = percent_5(lower), percent_5(upper)
        if lower_text != upper_text:
            raise ArithmeticError("displayed precision exceeds the bound")
        rows.append(table_row(LABELS[name], [percent_5(estimates["product"]),
                                            percent_5(estimates["minimum"]), lower_text]))
    rows.extend((
        "",
        "Tippett gains when misses fall in a single run or an interrupted run in this design. "
        "The product gains in the wider separation case. The ranking depends on the layout.",
        "",
        "[Exact fractions and Tippett brackets](r6_tippett.json) · [Original count-preserving layouts](r2_study.md#exact-count-preserving-clusters)",
        "",
        "Run `uv run --locked python -B -m validation.r6_tippett` to regenerate, or append `--check`.",
        "",
    ))
    return "\n".join(rows)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="compare artifacts without writing")
    args = parser.parse_args()
    data = comparison()
    outputs = (("r6_tippett.json", json.dumps(data, indent=2, default=str) + "\n"),
               ("r6_tippett.md", render(data)))
    for name, contents in outputs:
        path = HERE / name
        if args.check:
            if not path.is_file() or path.read_text(encoding="utf-8") != contents:
                parser.exit(1, f"stale study output {name}\n")
        else:
            path.write_text(contents, encoding="utf-8")
    print("R6 randomized Tippett artifacts match." if args.check else "Wrote R6 randomized Tippett artifacts.")


if __name__ == "__main__":
    main()
