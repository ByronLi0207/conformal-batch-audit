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


def _closed_fusion_bounds(
    audit: ExactAudit, misses: Sequence[int], tied_positions: Sequence[int],
    *, methods: Sequence[str], max_ties: int = _MAX_COMPLETION_TIES,
) -> dict[str, Fraction]:
    """Bound calibrated fusions over all feasible assignments of the cutoff ties."""
    if not tied_positions:
        result = audit.evaluate(misses)
        return {method: getattr(result, f"p_{method}") for method in methods}
    if len(tied_positions) <= max_ties:
        completion = list(misses)
        bounds = dict.fromkeys(methods, Fraction(0))
        for tie_misses in product((0, 1), repeat=len(tied_positions)):
            for position, miss in zip(tied_positions, tie_misses):
                completion[position] = miss
            result = audit.evaluate(completion)
            for method in methods:
                bounds[method] = max(bounds[method], getattr(result, f"p_{method}"))
            if all(bound == 1 for bound in bounds.values()):
                break
        return bounds

    # Both AC and min(A, C) are at most A. The strict count gives the
    # largest possible A because turning ties into misses increases K.
    count_tail = audit.count_tails[sum(misses)]
    bounds = {}
    for method in methods:
        cdf = audit.joint_tails[method]
        levels = tuple(cdf)
        at = bisect_right(levels, count_tail)
        bounds[method] = cdf[levels[at - 1]] if at else Fraction(0)
    return bounds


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
    product_bound = _closed_fusion_bounds(audit, misses, tied_positions, methods=("product",))["product"]
    return ClosedAuditResult(misses, cutoff, len(tied_positions), count_p, product_bound)
