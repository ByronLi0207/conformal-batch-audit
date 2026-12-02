"""Conservative inference when scores at the cutoff are always covered."""

from fractions import Fraction
from heapq import heappop, heappush
from itertools import accumulate
from typing import Iterable, Mapping, NamedTuple, Sequence

from .core import ExactAudit, Score, _checked_scores, _check_plan_score_lengths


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
        return "max-completion"


def _maximum_additions(
    optional: Sequence[int], contents: Mapping[int, Sequence[tuple[int, int]]],
    caps: Mapping[int, int],
) -> int:
    """Maximize the number of tied positions set to one under the window caps."""
    m = len(optional)
    edges: list[list[tuple[int, int]]] = [[] for _ in range(m + 1)]
    for i, free in enumerate(optional):
        edges[i].append((i + 1, free))
        edges[i + 1].append((i, 0))
    for width, cap in caps.items():
        for start, (fixed, free) in enumerate(contents[width]):
            available = cap - fixed
            if available < 0:
                return -1
            if available < free:
                edges[start].append((start + width, available))

    # An edge u -> v with weight c encodes X[v] - X[u] <= c for
    # the prefix counts of added misses. Shortest distances from X[0]=0
    # attain the componentwise greatest feasible integer prefix counts.
    distances = [0] + [m + 1] * m
    pending = [(0, 0)]
    while pending:
        distance, position = heappop(pending)
        if distance != distances[position]:
            continue
        if position == m:
            return distance
        for target, weight in edges[position]:
            upper = distance + weight
            if upper < distances[target]:
                distances[target] = upper
                heappush(pending, (upper, target))
    raise ArithmeticError("the finite prefix graph must reach the last position")


def _best_scan_tail(
    audit: ExactAudit, k: int, additions: int, optional: Sequence[int],
    contents: Mapping[int, Sequence[tuple[int, int]]],
) -> Fraction:
    scans = audit.scan_tails[k]
    support = tuple(scans)
    local = audit.local_tails[k]
    lower, upper = 0, len(support)
    # The smallest raw tail is always feasible. Larger thresholds require
    # smaller caps because each local hypergeometric tail decreases in count.
    while lower + 1 < upper:
        middle = (lower + upper) // 2
        raw = support[middle]
        caps = {width: sum(tail >= raw for tail in local[width]) - 1 for width in contents}
        # If a legal completion can add more than we need, delete any extra
        # added ones. Removing ones preserves every window upper bound.
        if _maximum_additions(optional, contents, caps) >= additions:
            lower = middle
        else:
            upper = middle
    return scans[support[lower]]


def _closed_fusion_bounds(
    audit: ExactAudit, misses: Sequence[int], tied_positions: Sequence[int],
    *, methods: Sequence[str],
) -> dict[str, Fraction]:
    """Maximize calibrated fusions over all assignments of the cutoff ties."""
    literal = audit.evaluate(misses)
    if not tied_positions:
        return {method: getattr(literal, f"p_{method}") for method in methods}

    def fused(count: Fraction, scan: Fraction) -> dict[str, Fraction]:
        scores = {"product": count * scan, "min": min(count, scan)}
        return {method: scores[method] for method in methods}

    best = fused(literal.p_count, literal.p_scan)
    optional = [0] * len(misses)
    for position in tied_positions:
        optional[position] = 1
    fixed_prefix = tuple(accumulate(misses, initial=0))
    optional_prefix = tuple(accumulate(optional, initial=0))
    contents = {
        width: tuple((fixed_prefix[start + width] - fixed_prefix[start],
                      optional_prefix[start + width] - optional_prefix[start])
                     for start in range(len(misses) - width + 1))
        for width in audit.plan.windows if width < len(misses)
    }
    for additions in range(1, len(tied_positions) + 1):
        k = literal.miss_count + additions
        count = audit.count_tails[k]
        # Each raw fusion is at most its count tail, which decreases in k.
        if count <= min(best.values()):
            break
        scan = _best_scan_tail(audit, k, additions, optional, contents)
        for method, score in fused(count, scan).items():
            best[method] = max(best[method], score)
    return {method: audit.joint_tails[method][score] for method, score in best.items()}


def score_closed_batch(
    audit: ExactAudit,
    calibration_scores: Iterable[Score],
    audit_scores: Iterable[Score],
) -> ClosedAuditResult:
    """Audit closed endpoints without randomizing equal audit scores.

    The observed misses use strict score exceedance. The product p-value
    bound is the maximum over attainable completions of the cutoff ties.
    At each possible miss total, a shortest-path search over window-count
    constraints gives the largest attainable scan tail without enumerating
    tie assignments. Any subset of the ties can be above the cutoff under
    tie randomization, so the maximum is conservative under exchangeability.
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
