"""Calibrate a pooled-rank scan and integrate power over exact race prefixes."""

from collections import Counter
from fractions import Fraction
from functools import lru_cache
from math import perm
from typing import Mapping, Sequence

from .r2_study import ZERO
from .r3_power import translated_indices
from .r5_rank_scan import ALPHA, GLOBAL, LAYOUTS, PLAN, ROOT_DEGREE, rank_sum_tails
from .r5_rank_scan import comparison as within_audit_comparison


# Counts below and at this attainable local tail verify that it is the first
# crossing of the nominal size.
RAW_CUTOFF = Fraction(2, 351)


def rank_sum_cuts(total: int, widths: Sequence[int], cutoff: Fraction) -> dict[int, tuple[int, int]]:
    """Smallest sums yielding a local tail at or below the cutoff, and below it."""
    cuts = {}
    for width in widths:
        tails = rank_sum_tails(total, width)
        unavailable = max(tails) + 1
        weak = min((value for value, tail in tails.items() if tail <= cutoff), default=unavailable)
        strict = min((value for value, tail in tails.items() if tail < cutoff), default=unavailable)
        cuts[width] = weak, strict
    return cuts


def relevant_rank(total: int, cuts: Mapping[int, tuple[int, int]]) -> int:
    """Lower ranks cannot complete a rejecting sum even beside the largest other ranks."""
    return max(1, min(weak - sum(range(total - width + 2, total + 1))
                      for width, (weak, _) in cuts.items()))


@lru_cache(maxsize=None)
def prefix_mass(total: int, n: int, degree: int, affected: int, depth: int,
                calibration_count: int, shifted_mask: int) -> Fraction:
    """Mass of an audit-labeled prefix with calibration identities summed out."""
    remaining = total + (degree - 1) * affected
    denominator = 1
    shifted_count = 0
    for index in range(depth):
        denominator *= remaining
        if shifted_mask & (1 << index):
            remaining -= degree
            shifted_count += 1
        else:
            remaining -= 1
    return Fraction(degree ** shifted_count * perm(n, calibration_count), denominator)


def rank_prefix_counts(n: int, size: int, cuts: Mapping[int, tuple[int, int]],
                       layouts: Mapping[str, Sequence[Sequence[int]]],
                       ) -> dict[str, tuple[Counter, Counter]]:
    """Group labeled rank-prefix patterns by which ranks fall on shifted rows."""
    total = n + size
    lowest = relevant_rank(total, cuts)
    windows = [(start, start + width, weak, strict)
               for width, (weak, strict) in cuts.items() for start in range(size - width + 1)]
    by_position = tuple(tuple((i, weak, strict) for i, (start, end, weak, strict) in enumerate(windows)
                              if start <= position < end) for position in range(size))
    sums = [0] * len(windows)
    assigned = [0] * size
    groups: dict[str, tuple[Counter, Counter]] = {name: (Counter(), Counter()) for name in layouts}
    targets = tuple((groups[case], placement) for case, placements in layouts.items()
                    for placement in placements)

    def visit(rank: int, calibration_count: int, unassigned: int, status: int) -> None:
        depth = total - rank
        if status == 2 or rank < lowest:
            if status:
                for (below, equal), placement in targets:
                    shifted_mask = sum(assigned[position] for position in placement)
                    counts = below if status == 2 else equal
                    counts[depth, calibration_count, shifted_mask] += 1
            return

        if calibration_count < n:
            visit(rank - 1, calibration_count + 1, unassigned, status)

        candidates = unassigned
        while candidates:
            bit = candidates & -candidates
            candidates ^= bit
            position = bit.bit_length() - 1
            assigned[position] = 1 << depth
            next_status = status
            for index, weak, strict in by_position[position]:
                sums[index] += rank
                if sums[index] >= strict:
                    next_status = 2
                elif sums[index] >= weak and next_status == 0:
                    next_status = 1
            visit(rank - 1, calibration_count, unassigned ^ bit, next_status)
            for index, _, _ in by_position[position]:
                sums[index] -= rank
            assigned[position] = 0

    visit(total, 0, (1 << size) - 1, 0)
    return groups


def rank_probabilities(n: int, size: int, degree: int,
                       cuts: Mapping[int, tuple[int, int]],
                       layouts: Mapping[str, Sequence[Sequence[int]]],
                       ) -> dict[str, tuple[Fraction, Fraction]]:
    groups = rank_prefix_counts(n, size, cuts, layouts)
    return {
        case: tuple(sum((count * prefix_mass(n + size, n, degree, len(placements[0]), *key)
                         for key, count in counter.items()), ZERO) / len(placements)
                    for counter in groups[case])
        for case, placements in layouts.items()
    }


def comparison() -> dict:
    n, size = PLAN.n_calibration, PLAN.batch_size
    total = n + size
    cuts = rank_sum_cuts(total, PLAN.windows, RAW_CUTOFF)
    layouts = {"null": ((),)}
    layouts.update({name: translated_indices(size, widths, gap)
                    for name, (widths, gap) in {**LAYOUTS, **GLOBAL}.items()})
    probabilities = rank_probabilities(n, size, ROOT_DEGREE, cuts, layouts)
    below_null, equal_null = probabilities["null"]
    assert below_null < ALPHA <= below_null + equal_null
    gamma = (ALPHA - below_null) / equal_null
    within_audit_power = within_audit_comparison()["power"]
    power = {}
    for case, (below, equal) in probabilities.items():
        reference = within_audit_power[case]
        power[case] = {"product": reference["product"], "count": reference["count"],
                       "within_audit_rank_scan": reference["rank_scan"],
                       "pooled_rank_scan": below + gamma * equal,
                       "pooled_strict_rejection": below, "pooled_boundary_probability": equal}

    total_assignments = perm(total, size)
    assert power["null"]["pooled_rank_scan"] == ALPHA
    assert all((p * total_assignments).denominator == 1 for p in (below_null, equal_null))
    return {
        "plan": {"n_calibration": n, "rank": PLAN.rank, "batch_size": size, "windows": PLAN.windows},
        "target_size": ALPHA,
        "root_degree": ROOT_DEGREE,
        "raw_cutoff": RAW_CUTOFF,
        "rank_sum_cutoffs": {width: {"weak": weak, "strict": strict} for width, (weak, strict) in cuts.items()},
        "lowest_relevant_pooled_rank": relevant_rank(total, cuts),
        "null_rank_assignments": total_assignments,
        "null_strict_assignments": int(below_null * total_assignments),
        "null_boundary_assignments": int(equal_null * total_assignments),
        "reject_at_boundary": gamma,
        "power": power,
    }
