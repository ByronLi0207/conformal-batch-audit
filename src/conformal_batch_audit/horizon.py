"""Calibrate and score a fixed horizon with a shared calibration cutoff."""

from bisect import bisect_right
from fractions import Fraction
from itertools import chain, islice
from math import comb
from typing import Iterable, NamedTuple, Optional

from .core import (
    AuditPlan, ExactAudit, Probability, Score, _beta_binomial_mass,
    _check_plan_score_lengths, _integer, _probability, score_batch,
)


class HorizonCalibration(NamedTuple):
    """Exact product cutoff per batch and attained probability of any null alarm."""

    cutoff: Fraction
    attained_size: Fraction


class _HorizonNull:
    """Reusable pooled-rank weights and conditional no-alarm word counts."""

    def __init__(self, audit: ExactAudit, horizon: int) -> None:
        self.horizon = horizon
        plan = audit.plan
        total = plan.batch_size * horizon
        masses = _beta_binomial_mass(plan.n_calibration, plan.rank, total)
        self.word_probabilities = tuple(mass / comb(total, k) for k, mass in enumerate(masses))

        product_cdf = audit.joint_tails["product"]
        self.supports = []
        for k, scan_row in enumerate(audit.scan_tails):
            word_count = comb(plan.batch_size, k)
            levels: list[Fraction] = []
            safe_counts = [word_count]
            for tail in scan_row.values():
                levels.append(product_cdf[audit.count_tails[k] * tail])
                safe = (1 - tail) * word_count
                if safe.denominator != 1:
                    raise ArithmeticError("a conditional scan tail must count whole words")
                safe_counts.append(safe.numerator)
            self.supports.append((tuple(levels), tuple(safe_counts)))

    def size_at(self, cutoff: Fraction) -> Fraction:
        safe_by_total = [safe[bisect_right(levels, cutoff)] for levels, safe in self.supports]
        # Convolve the no-alarm word counts, indexed by the pooled miss count.
        coefficients = [1]
        for _ in range(self.horizon):
            product = [0] * (len(coefficients) + len(safe_by_total) - 1)
            for i, left in enumerate(coefficients):
                for j, right in enumerate(safe_by_total):
                    product[i + j] += left * right
            coefficients = product
        return 1 - sum(coefficient * probability for coefficient, probability
                       in zip(coefficients, self.word_probabilities))


def _positive_horizon(horizon: int) -> int:
    batch_count = _integer(horizon, "horizon")
    if batch_count < 1:
        raise ValueError("horizon must be positive")
    return batch_count


def calibrate_horizon(
    audit: ExactAudit, *, horizon: int, alpha: Probability = Fraction(1, 20),
) -> HorizonCalibration:
    """Calibrate the chance of any product alarm in a prespecified horizon.

    Return the largest attainable per-batch cutoff with overall null rejection
    probability at most alpha. A zero cutoff means no batch can alarm. Use the
    exact fraction with the inclusive decision rule p <= cutoff.

    Freeze the calibration plan, number of batches, and ordered row identities
    before seeing scores. The guarantee requires joint exchangeability of all
    scores in that order and one independent pooled tie permutation, as used
    by `score_horizon`. Its decisions are available after all batches arrive.
    """
    if not isinstance(audit, ExactAudit):
        raise TypeError("audit must be an ExactAudit")
    batches = _positive_horizon(horizon)
    target = _probability(alpha)
    if batches == 1:
        boundary = audit.null_size("product", target)
        return HorizonCalibration(boundary, boundary)
    if target in (0, 1):
        return HorizonCalibration(target, target)

    null = _HorizonNull(audit, batches)
    levels = (Fraction(0), *sorted(audit.joint_tails["product"].values()))
    lower, upper = 0, len(levels)
    attained = Fraction(0)
    while lower + 1 < upper:
        middle = (lower + upper) // 2
        risk = null.size_at(levels[middle])
        if risk <= target:
            lower, attained = middle, risk
        else:
            upper = middle
    return HorizonCalibration(levels[lower], attained)


class ScoredHorizon(NamedTuple):
    """Miss words in batch order, the shared cutoff, and its tie replay code."""

    misses: tuple[tuple[int, ...], ...]
    threshold: Score
    tie_seed: Optional[int]


def score_horizon(
    calibration_scores: Iterable[Score],
    audit_batches: Iterable[Iterable[Score]],
    plan: AuditPlan,
    *,
    horizon: int,
    tie_seed: Optional[int] = None,
) -> ScoredHorizon:
    """Score a prespecified horizon with a single cutoff tie ordering.

    Batch boundaries and row order must be frozen before observing the scores,
    and the pooled ordered identities must be jointly exchangeable for exact
    pooled-rank inference. All audit scores equal to the cutoff share one
    uniform permutation with the calibration scores equal to it. A supplied
    tie code replays the draw on the same ordered data. The guarantee averages
    over an independent tie order. Provide all prespecified batches before
    reporting decisions, including when cutoff ties occur in later batches.
    """
    if not isinstance(plan, AuditPlan):
        raise TypeError("plan must be an AuditPlan")
    batch_count = _positive_horizon(horizon)
    batches = tuple(islice(audit_batches, batch_count + 1))
    if len(batches) != batch_count:
        raise ValueError(f"expected {batch_count} audit batches in the prespecified horizon")

    calibration = tuple(calibration_scores)
    rows = tuple(tuple(batch) for batch in batches)
    width = plan.batch_size
    for row in rows:
        _check_plan_score_lengths(plan, len(calibration), len(row))
    pooled = score_batch(calibration, chain.from_iterable(rows), plan.rank, tie_seed=tie_seed)
    words = tuple(pooled.misses[start:start + width] for start in range(0, len(pooled.misses), width))
    return ScoredHorizon(words, pooled.threshold, pooled.tie_seed)
