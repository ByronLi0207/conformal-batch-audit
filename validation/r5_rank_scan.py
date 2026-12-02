"""Compare a score-rank scan and miss diagnostics at the same exact size."""

import argparse
from collections import Counter
from fractions import Fraction
from itertools import combinations, permutations
import json
from math import comb, factorial
from pathlib import Path
from typing import Iterable, Sequence

from conformal_batch_audit import AuditPlan, ExactAudit

from .r2_study import ZERO, attained_size, matched_boundary, percent, table_row
from .r3_power import describe_plan, exact_shift_power, translated_indices


HERE = Path(__file__).resolve().parent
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
LABELS = {
    "null": "Null",
    "contiguous": "One block of four",
    "interrupted": "Two blocks of two, gap of one",
    "separated": "Two blocks of two, gap of three",
    "dispersed": "Four single positions, gaps of one",
    "global": "All eight positions shifted",
}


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


def render(data: dict) -> str:
    alpha = percent(data["target_size"], 0)
    table = "\n".join((
        table_row("Layout", ["Product", "Count", "Score-rank scan"]),
        table_row("---", ["---:"] * 3),
        *(table_row(LABELS[name], [percent(value) for value in tests.values()])
          for name, tests in data["power"].items()),
    ))
    return f"""# Exact power of a score-rank scan

The design uses {describe_plan(PLAN)}. Assign ranks from least to greatest and keep each rank at its original audit position. At each planned window the scan computes the upper tail of the sum of ranks sampled uniformly without replacement. It takes the smallest such tail across the windows. The null of jointly exchangeable continuous scores gives a uniform distribution over all {data['permutations_enumerated']:,} audit-rank permutations. Their exact distribution accounts for overlapping windows.

Use a single boundary on the minimum local tail. The rank scan rejects below `{data['rank_scan_raw_cutoff']}` and rejects at equality with probability `{data['rank_scan_boundary_randomization']}`. This gives exact marginal size {alpha}, the same as the product and count comparisons with their own randomized boundaries.

Base and calibration scores are independent uniforms. In each alternative, affected audit scores are replaced with their degree-{data['root_degree']} roots. Each layout is uniformly translated over the starts for which it fits. The four localized layouts shift the same number of scores. The global layout shifts all audit scores and preserves their within-batch ranks.

For exact rank power, take minus the logarithm of each score. Its distribution is exponential with rate 1 for background and rate {data['root_degree']} for a shifted score. For a labeled descending score order, multiply the rate of the next row divided by the sum of the remaining rates. Enumerate orders, average their masses over the declared translations and sum the masses weighted by the randomized decision. Product and count power use the exact beta integration of the binary miss words. [Miss-word integration](r3_power.md#exact-power-with-nonlinear-score-shifts)

{table}

A monotone shift of every audit score leaves the ranks unchanged, so rank-scan power equals its size in the global case. Product and count use the calibration cutoff and can detect that shift. The localized rows describe the stated nonlinear score model and small design.

[Exact fractions and design](r5_rank_scan.json)

Run `uv run --locked python -B -m validation.r5_rank_scan` to regenerate, or append `--check` for a read-only comparison.
"""


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="compare artifacts without writing")
    options = parser.parse_args()
    data = comparison()
    for name, contents in (("r5_rank_scan.json", json.dumps(data, default=str, indent=2) + "\n"),
                           ("r5_rank_scan.md", render(data))):
        path = HERE / name
        if options.check:
            if not path.is_file() or path.read_text(encoding="utf-8") != contents:
                parser.exit(1, f"stale study output {name}\n")
        else:
            path.write_text(contents, encoding="utf-8")
    print("R5 score-rank scan artifacts match." if options.check
          else "Wrote R5 score-rank scan artifacts.")


if __name__ == "__main__":
    main()
