"""Conservative inference when scores at the cutoff are always covered."""

from bisect import bisect_right
from fractions import Fraction
from typing import Iterable, NamedTuple

from .core import ExactAudit, Score, _checked_scores


class ClosedAuditResult(NamedTuple):
    """Literal closed-endpoint misses and conservative null tail probabilities."""

    misses: tuple[int, ...]
    threshold: Score
    tied_audit_count: int
    p_count: Fraction
    p_product_bound: Fraction


def score_closed_batch(
    audit: ExactAudit,
    calibration_scores: Iterable[Score],
    audit_scores: Iterable[Score],
) -> ClosedAuditResult:
    """Audit closed endpoints without randomizing equal audit scores.

    The observed misses use strict score exceedance. Their count is no
    greater than any randomized tie completion's count. When an audit
    score ties the cutoff, bound the product p-value by G(A(K_closed)),
    where A is the decreasing count tail and G is the product null CDF.
    This envelope yields a conservative decision under the same joint
    exchangeability assumption. It can lose sensitivity to clustering.
    """
    calibration = _checked_scores(calibration_scores, "calibration scores")
    observed = _checked_scores(audit_scores, "audit scores")
    plan = audit.plan
    if len(calibration) != plan.n_calibration or len(observed) != plan.batch_size:
        raise ValueError("score lengths must match the audit plan")

    cutoff = sorted(calibration)[plan.rank - 1]
    misses = tuple(int(score > cutoff) for score in observed)
    ties = sum(score == cutoff for score in observed)
    count_p = audit.count_tails[sum(misses)]
    if ties:
        product_cdf = audit.joint_tails["product"]
        levels = tuple(product_cdf)
        at = bisect_right(levels, count_p)
        product_bound = product_cdf[levels[at - 1]] if at else Fraction(0)
    else:
        product_bound = audit.evaluate(misses).p_product
    return ClosedAuditResult(misses, cutoff, ties, count_p, product_bound)
