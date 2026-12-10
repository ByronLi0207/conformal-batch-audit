"""Compare a score-rank scan and miss diagnostics at the same exact size."""

from collections import Counter
from fractions import Fraction
from itertools import combinations, permutations
from math import comb, factorial
from typing import Iterable, Sequence

from conformal_batch_audit import AuditPlan, ExactAudit

from .r2_study import ZERO, attained_size, matched_boundary
from .r3_power import exact_shift_power, translated_indices


PLAN = AuditPlan(19, 18, 8, (2, 3))
ALPHA = Fraction(1, 20)
ROOT_DEGREE = 3
LAYOUTS = {
    "contiguous": ((4,), 0),
    "interrupted": ((2, 2), 1),
    "separated": ((2, 2), 3),
    "dispersed": ((1, 1, 1, 1), 1),
}
GLOBAL = {"global": ((PLAN.batch_size,), 0)}


def rank_sum_tails(size: int, width: int) -> dict[int, Fraction]:
    """Exact fixed-window upper tails from sampling ranks without replacement."""
    totals = Counter(sum(ranks) for ranks in combinations(range(1, size + 1), width))
    tails = {}
    cumulative = 0
    total = comb(size, width)
    for value in sorted(totals, reverse=True):
        cumulative += totals[value]
        tails[value] = Fraction(cumulative, total)
    return tails


def rank_order_statistics(
    size: int, widths: Sequence[int],
) -> Iterable[tuple[tuple[int, ...], Fraction]]:
    """Enumerate audit rank orders and their minimum local rank-sum tails."""
    tails = [(width, rank_sum_tails(size, width)) for width in widths]
    for ranks in permutations(range(1, size + 1)):
        prefix = [0]
        for rank in ranks:
            prefix.append(prefix[-1] + rank)
        statistic = min(
            by_sum[max(prefix[start + width] - prefix[start] for start in range(size - width + 1))]
            for width, by_sum in tails
        )
        yield ranks, statistic


def rank_permutation_mass(size: int, shifted: int, rank_mask: int, degree: int) -> Fraction:
    """Mass of one labeled descending score order for a given shifted-rank mask."""
    total_rate = size + (degree - 1) * shifted
    mass = Fraction(1)
    for rank_index in range(size):
        rate = degree if rank_mask & (1 << rank_index) else 1
        mass *= Fraction(rate, total_rate)
        total_rate -= rate
    return mass


def rank_power(
    orderings: Sequence[tuple[tuple[int, ...], Fraction]],
    placements: Sequence[Sequence[int]],
    size: int,
    degree: int,
    boundary: tuple[Fraction, Fraction],
) -> Fraction:
    """Integrate rank-scan rejection over uniformly translated shifts."""
    cutoff, gamma = boundary
    below: Counter[int] = Counter()
    at_boundary: Counter[int] = Counter()
    for ranks, statistic in orderings:
        if statistic > cutoff:
            continue
        counts = below if statistic < cutoff else at_boundary
        for placement in placements:
            # Descending score order starts at the largest numeric rank.
            mask = sum(1 << (size - ranks[position]) for position in placement)
            counts[mask] += 1
    shifted = len(placements[0])
    return sum((
        (below[mask] + gamma * at_boundary[mask]) * rank_permutation_mass(size, shifted, mask, degree)
        for mask in below.keys() | at_boundary.keys()
    ), ZERO) / len(placements)


def comparison() -> dict:
    audit = ExactAudit(PLAN)
    size = PLAN.batch_size
    orders = list(rank_order_statistics(size, PLAN.windows))
    permutations_count = factorial(size)
    counts = Counter(statistic for _, statistic in orders)
    null = {statistic: Fraction(count, permutations_count) for statistic, count in counts.items()}
    boundary = matched_boundary(null, ALPHA)
    rank_null_size = attained_size(null.items(), boundary)
    assert rank_null_size == ALPHA

    original = exact_shift_power(audit, ALPHA, ROOT_DEGREE, LAYOUTS,
                                 likelihood_reference="contiguous")["power"]
    global_power = exact_shift_power(audit, ALPHA, ROOT_DEGREE, GLOBAL,
                                     likelihood_reference="global")["power"]
    layouts = {**LAYOUTS, **GLOBAL}
    power = {"null": {"product": original["null"]["product"], "count": original["null"]["count"],
                      "rank_scan": rank_null_size}}
    for name, (widths, gap) in layouts.items():
        probabilities = (original if name in original else global_power)[name]
        placements = translated_indices(size, widths, gap)
        power[name] = {
            "product": probabilities["product"],
            "count": probabilities["count"],
            "rank_scan": rank_power(orders, placements, size, ROOT_DEGREE, boundary),
        }
    assert power["global"]["rank_scan"] == ALPHA
    return {
        "plan": {"n_calibration": PLAN.n_calibration, "rank": PLAN.rank,
                 "batch_size": size, "windows": PLAN.windows},
        "target_size": ALPHA,
        "root_degree": ROOT_DEGREE,
        "layouts": {name: {"widths": widths, "gap": gap} for name, (widths, gap) in layouts.items()},
        "permutations_enumerated": permutations_count,
        "rank_scan_raw_cutoff": boundary[0],
        "rank_scan_boundary_randomization": boundary[1],
        "power": power,
    }
