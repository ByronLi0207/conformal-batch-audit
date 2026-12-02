"""Score a fixed set of audit batches using one shared calibration cutoff."""

from itertools import chain, islice
from typing import Iterable, NamedTuple, Optional

from .core import AuditPlan, Score, _check_plan_score_lengths, _integer, score_batch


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
    over an independent tie order.
    """
    if not isinstance(plan, AuditPlan):
        raise TypeError("plan must be an AuditPlan")
    batch_count = _integer(horizon, "horizon")
    if batch_count < 1:
        raise ValueError("horizon must be positive")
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
