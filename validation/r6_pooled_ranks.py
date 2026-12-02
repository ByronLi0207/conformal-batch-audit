"""Calibrate a pooled-rank scan and integrate power over exact race prefixes."""

import argparse
from collections import Counter
from fractions import Fraction
from functools import lru_cache
import json
from math import perm
from pathlib import Path
from typing import Mapping, Sequence

from .r2_study import ZERO, percent, table_row
from .r3_power import translated_indices
from .r5_rank_scan import ALPHA, GLOBAL, LABELS, LAYOUTS, PLAN, ROOT_DEGREE, rank_sum_tails


HERE = Path(__file__).resolve().parent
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
    source = json.loads((HERE / "r5_rank_scan.json").read_text(encoding="utf-8"))
    power = {}
    for case, (below, equal) in probabilities.items():
        old = source["power"][case]
        power[case] = {"product": Fraction(old["product"]), "count": Fraction(old["count"]),
                       "within_audit_rank_scan": Fraction(old["rank_scan"]),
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


def render(data: dict) -> str:
    plan = data["plan"]
    table = "\n".join((
        table_row("Layout", ["Product", "Count", "Within-audit rank scan", "Pooled-rank scan"]),
        table_row("---", ["---:"] * 4),
        *(table_row(LABELS[name], [percent(row[method], 4) for method in
                                  ("product", "count", "within_audit_rank_scan", "pooled_rank_scan")])
          for name, row in data["power"].items()),
    ))
    contiguous = data["power"]["contiguous"]
    global_power = data["power"]["global"]
    return f"""# Exact power of a pooled-rank scan

Use {plan['n_calibration']} calibration scores, {plan['batch_size']} ordered audit scores, and windows of {', '.join(map(str, plan['windows']))}. Rank calibration and audit scores together, then keep each audit rank in its original position. Take the smallest fixed-window rank-sum upper tail across all planned windows. Each local tail samples ranks without replacement from the complete pooled rank set.

The pooled local-tail boundary is `{data['raw_cutoff']}`. Under joint exchangeability of continuous scores, the null assigns distinct pooled ranks uniformly to ordered audit positions. Of its {data['null_rank_assignments']:,} assignments, {data['null_strict_assignments']:,} give a statistic strictly below the boundary and {data['null_boundary_assignments']:,} equal it. Reject at equality with probability `{data['reject_at_boundary']}` to attain exactly 5%. Ranks below {data['lowest_relevant_pooled_rank']} cannot contribute to an eligible window even alongside the largest other ranks. They can be left unresolved when counting both events.

For the score-shift comparison, use the same independent uniforms and degree-{data['root_degree']} roots of uniforms as the within-audit scan. Each localized shift starts uniformly over its admissible translations. Taking negative logarithms turns the scores into exponential arrival times with rates one and {data['root_degree']}. For a specific descending score-order prefix, multiply each selected row's rate divided by the remaining total rate. A calibration selection sums over the remaining calibration identities. The enumeration groups prefixes by length, number of calibration selections and locations of shifted selections among the descending ranks. It stops at a strict rejection and otherwise resolves the highest relevant rank band. Sum those exact prefix masses and the randomized fraction of boundary cases. No simulated samples enter the threshold or the power results.

{table}

For one shifted block, the pooled-rank scan has power {percent(contiguous['pooled_rank_scan'], 4)} and the product has {percent(contiguous['product'], 4)}. When all audit scores are transformed, the pooled ranks retain information about their relative level compared with calibration. The pooled scan then has power {percent(global_power['pooled_rank_scan'], 4)} and the within-audit scan has {percent(global_power['within_audit_rank_scan'], 4)}. The rankings apply to these stated designs and alternatives.

[Exact fractions and boundaries](r6_pooled_ranks.json) · [Score-shift model and within-audit reference](r5_rank_scan.md)

Run `uv run --locked python -B -m validation.r6_pooled_ranks` to regenerate, or append `--check`.
"""


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="compare artifacts without writing")
    args = parser.parse_args()
    data = comparison()
    outputs = (("r6_pooled_ranks.json", json.dumps(data, indent=2, default=str) + "\n"),
               ("r6_pooled_ranks.md", render(data)))
    for name, contents in outputs:
        path = HERE / name
        if args.check:
            if not path.is_file() or path.read_text(encoding="utf-8") != contents:
                parser.exit(1, f"stale study output {name}\n")
        else:
            path.write_text(contents, encoding="utf-8")
    print("R6 pooled-rank artifacts match." if args.check else "Wrote R6 pooled-rank artifacts.")


if __name__ == "__main__":
    main()
