"""Conservative inference when scores at the cutoff are always covered."""

from bisect import bisect_right
from fractions import Fraction
from itertools import product
from typing import Iterable, NamedTuple, Sequence

from .core import ExactAudit, Score, _checked_scores, _check_plan_score_lengths


# Limit enumeration to at most 4,096 evaluations after building the null table.
_MAX_COMPLETION_TIES = 12


class ClosedAuditResult(NamedTuple):
    """Literal closed-endpoint misses and conservative null tail probabilities."""

    misses: tuple[int, ...]
    threshold: Score
    tied_audit_count: int
    p_count: Fraction
    p_product_bound: Fraction

    @property
    def calibration_method(self) -> str:
        """Identify how the reported product p-value was obtained."""
        if self.tied_audit_count == 0:
            return "no-audit-ties"
        if self.tied_audit_count <= _MAX_COMPLETION_TIES:
            return "max-completion"
        return "count-envelope"


def _closed_product_bound(
    audit: ExactAudit, misses: Sequence[int], tied_positions: Sequence[int],
    *, max_ties: int = _MAX_COMPLETION_TIES,
) -> Fraction:
    if not tied_positions:
        return audit.evaluate(misses).p_product
    if len(tied_positions) <= max_ties:
        completion = list(misses)
        product_bound = Fraction(0)
        for tie_misses in product((0, 1), repeat=len(tied_positions)):
            for position, miss in zip(tied_positions, tie_misses):
                completion[position] = miss
            product_bound = max(product_bound, audit.evaluate(completion).p_product)
            if product_bound == 1:
                break
        return product_bound
    product_cdf = audit.joint_tails["product"]
    levels = tuple(product_cdf)
    at = bisect_right(levels, audit.count_tails[sum(misses)])
    return product_cdf[levels[at - 1]] if at else Fraction(0)


def score_closed_batch(
    audit: ExactAudit,
    calibration_scores: Iterable[Score],
    audit_scores: Iterable[Score],
) -> ClosedAuditResult:
    """Audit closed endpoints without randomizing equal audit scores.

    The observed misses use strict score exceedance. Up to 12 audit scores
    tied at the cutoff, maximize the product p-value over every attainable
    completion. Any subset of tied audit scores can lie above the cutoff
    calibrator in a tie ordering, so this maximum dominates every ordinary
    randomized product p-value for the same scores.

    Above 12 ties, use G(A(K_closed)), where A is the decreasing count tail
    and G is the product null CDF. Each completion has at least K_closed
    misses and a scan p-value at most one, so this bound dominates the same
    maximum. Both bounds give conservative inference under joint exchangeability.
    """
    calibration = _checked_scores(calibration_scores, "calibration scores")
    observed = _checked_scores(audit_scores, "audit scores").keys
    plan = audit.plan
    _check_plan_score_lengths(plan, len(calibration.keys), len(observed))

    cutoff, cutoff_key = calibration.cutoff(plan.rank)
    misses = tuple(int(score > cutoff_key) for score in observed)
    tied_positions = [i for i, score in enumerate(observed) if score == cutoff_key]
    count_p = audit.count_tails[sum(misses)]
    product_bound = _closed_product_bound(audit, misses, tied_positions)
    return ClosedAuditResult(misses, cutoff, len(tied_positions), count_p, product_bound)
