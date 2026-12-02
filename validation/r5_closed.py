"""Exact null comparisons for two exchangeable pooled score multisets."""

import argparse
from collections import defaultdict
from fractions import Fraction
from itertools import combinations, permutations, product
import json
from math import comb, factorial
from pathlib import Path

from conformal_batch_audit import AuditPlan, ExactAudit
from conformal_batch_audit.closed import _closed_fusion_bounds
from validation.r1_examples import conditional_product_size, probability


ALPHA = Fraction(1, 20)


def _product_acceptance_caps(audit: ExactAudit, misses: int) -> tuple[int, ...]:
    """Translate a fixed-count product rejection region into window caps."""
    count_p = audit.count_tails[misses]
    cdf = audit.joint_tails["product"]
    largest_rejected_tail = max(
        (tail for tail, scan_p in audit.scan_tails[misses].items() if cdf[count_p * scan_p] <= ALPHA),
        default=Fraction(0),
    )
    return tuple(
        max((k for k, tail in enumerate(audit.local_tails[misses][width])
             if tail > largest_rejected_tail), default=-1)
        for width in audit.plan.windows
    )


def _paired_acceptance_count(
    size: int, misses: int, windows: tuple[tuple[int, int, int], ...],
) -> int:
    """Count strict words and marked zeros accepted with the mark left out and added."""
    width_max = max(width for width, _, _ in windows)
    suffix_mask = (1 << (width_max - 1)) - 1
    popcounts = tuple(bin(bits).count("1") for bits in range(1 << width_max))
    records = {(0, 0, -1): 1}
    for length in range(1, size + 1):
        next_records = defaultdict(int)
        constraints = [(width, (1 << width) - 1, lower, upper)
                       for width, lower, upper in windows if width <= length]
        for (suffix, count, age), ways in records.items():
            # Age -1 means unmarked, and age width_max means the mark has
            # passed beyond the suffix and cannot affect any later window.
            next_age = min(age + 1, width_max) if age >= 0 else -1
            for bit in (0, 1):
                total = count + bit
                if not total <= misses <= total + size - length:
                    continue
                candidate = (suffix << 1) | bit
                ages = (next_age, 0) if age == -1 and bit == 0 else (next_age,)
                for marker in ages:
                    for width, mask, lower, upper in constraints:
                        strict_count = popcounts[candidate & mask]
                        completed_count = strict_count + (0 <= marker < width)
                        if strict_count > lower or completed_count > upper:
                            break
                    else:
                        next_records[candidate & suffix_mask, total, marker] += ways
        records = next_records
    return sum(ways for (_, _, age), ways in records.items() if age >= 0)


def product_comparison() -> dict:
    plan = AuditPlan(39, 36, 40, (4, 7))
    audit = ExactAudit(plan)
    before, after = 6, 7
    accepted_before = _product_acceptance_caps(audit, before)
    accepted_after = _product_acceptance_caps(audit, after)
    marked_words = comb(plan.batch_size, before) * (plan.batch_size - before)
    both_accept = Fraction(
        _paired_acceptance_count(plan.batch_size, before,
                                 tuple(zip(plan.windows, accepted_before, accepted_after))),
        marked_words,
    )
    reject_before = conditional_product_size(audit, before)
    reject_after = conditional_product_size(audit, after)
    both_reject = reject_before + reject_after - 1 + both_accept

    # Each orientation splits the tied pair at pooled ranks 69 and 70
    # between calibration and audit. There are 35 calibrators below and 3
    # above the pair. All other assignments have the ordinary decision.
    one_orientation = Fraction(comb(68, 35) * comb(9, 3), comb(79, 39))
    random_ties = audit.null_size("product", ALPHA)
    strict_labels = random_ties + one_orientation * (reject_before - reject_after)
    old_bound = max(p for score, p in audit.joint_tails["product"].items()
                    if score <= audit.count_tails[before])
    old_hybrid = random_ties + one_orientation * (2 * (old_bound <= ALPHA) - reject_before - reject_after)
    corrected = random_ties + one_orientation * (2 * both_reject - reject_before - reject_after)
    return {
        "design": {"n_calibration": 39, "rank": 36, "batch_size": 40, "windows": [4, 7]},
        "tied_pooled_ranks": [69, 70],
        "acceptance_caps_tie_covered": list(accepted_before),
        "acceptance_caps_tie_missed": list(accepted_after),
        "orientation_probability": probability(one_orientation),
        "split_tie_conditional_both_flag": probability(both_reject),
        "randomized_ties_size": probability(random_ties),
        "unsafe_strict_size": probability(strict_labels),
        "old_hybrid_count_envelope_size": probability(old_hybrid),
        "completion_maximum_size": probability(corrected),
    }


def minimum_comparison() -> dict:
    plan = AuditPlan(4, 1, 5, (2,))
    audit = ExactAudit(plan)
    pooled = (0, 0, 0, 0, 1, 2, 3, 4, 5)
    word_p = {word: audit.evaluate(word).p_min for word in product((0, 1), repeat=plan.batch_size)}
    naive = corrected = 0
    bounds = {}
    for calibration in combinations(range(len(pooled)), plan.n_calibration):
        cutoff = min(pooled[i] for i in calibration)
        remainder = tuple(score for i, score in enumerate(pooled) if i not in calibration)
        for batch in permutations(remainder):
            strict = tuple(int(score > cutoff) for score in batch)
            tied = tuple(i for i, score in enumerate(batch) if score == cutoff)
            if (strict, tied) not in bounds:
                completion = list(strict)
                candidates = []
                for bits in product((0, 1), repeat=len(tied)):
                    for i, value in zip(tied, bits):
                        completion[i] = value
                    candidates.append(word_p[tuple(completion)])
                expected = max(candidates)
                assert _closed_fusion_bounds(audit, strict, tied, methods=("min",))["min"] == expected
                bounds[strict, tied] = expected
            naive += word_p[strict] <= ALPHA
            corrected += bounds[strict, tied] <= ALPHA
    # Repeated values still correspond to distinct labelled permutations.
    assignments = comb(len(pooled), plan.n_calibration) * factorial(plan.batch_size)
    return {
        "design": {"n_calibration": 4, "rank": 1, "batch_size": 5, "windows": [2]},
        "pooled_scores": list(pooled),
        "randomized_ties_size": probability(audit.null_size("min", ALPHA)),
        "unsafe_strict_size": probability(Fraction(naive, assignments)),
        "completion_maximum_size": probability(Fraction(corrected, assignments)),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="verify without writing")
    args = parser.parse_args()
    product_evidence = product_comparison()
    minimum_evidence = minimum_comparison()
    evidence = {"alpha": str(ALPHA), "product": product_evidence, "minimum": minimum_evidence}
    payload = json.dumps(evidence, indent=2) + "\n"
    path = Path(__file__).with_name("r5_closed.json")
    if args.check:
        if path.read_text(encoding="utf-8") != payload:
            parser.error("R5 closed-endpoint evidence differs from its checked-in output")
    else:
        path.write_text(payload, encoding="utf-8")
    print("R5 closed endpoints: product size "
          f"{product_evidence['old_hybrid_count_envelope_size']['value']:.6%} with the old hybrid bound and "
          f"{product_evidence['completion_maximum_size']['value']:.6%} with the tie-completion maximum. "
          f"Minimum strict size {minimum_evidence['unsafe_strict_size']['value']:.6%}, "
          f"corrected {minimum_evidence['completion_maximum_size']['value']:.6%}.")


if __name__ == "__main__":
    main()
