"""Integrate a randomized-component Tippett rule without simulation."""

from fractions import Fraction
from math import isqrt
from typing import Sequence

from conformal_batch_audit import AuditPlan, ExactAudit

from .r2_study import ONE, ZERO, bit_word, pvalue_mass, rejection_chance


PLAN = AuditPlan(39, 36, 40, (4, 7))
ALPHA = Fraction(1, 20)
SCALE = 10 ** 40
PATTERNS = (
    ("contiguous", 1, 0),
    ("interrupted", 2, 1),
    ("separated", 2, 8),
)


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
    for name, runs, gap in PATTERNS:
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
