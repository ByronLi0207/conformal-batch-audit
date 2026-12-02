from collections import Counter
from fractions import Fraction
from itertools import permutations
from math import factorial

import pytest

from conformal_batch_audit import AuditPlan, score_horizon


def test_pooled_tie_codes_match_all_labeled_rank_orders():
    plan = AuditPlan(2, 2, 2, (1,))
    calibration = (0, 0)
    batches = ((0, 0), (0, 0))
    observed = Counter()
    for code in range(factorial(6)):
        scored = score_horizon(calibration, batches, plan, horizon=2, tie_seed=code)
        assert scored.threshold == 0 and scored.tie_seed == code
        observed[scored.misses] += 1

    expected = Counter()
    for ranks in permutations(range(6)):
        cutoff = max(ranks[:2])
        first = tuple(int(rank > cutoff) for rank in ranks[2:4])
        second = tuple(int(rank > cutoff) for rank in ranks[4:])
        expected[first, second] += 1
    assert observed == expected


def test_horizon_preserves_batch_and_row_order():
    plan = AuditPlan(3, 2, 2, (1,))
    scored = score_horizon(iter([2, Fraction(17, 2), 10]),
                           (iter(batch) for batch in ((9, 0), (7, 11))), plan, horizon=2)
    assert scored.misses == ((1, 0), (0, 1))
    assert scored.threshold == Fraction(17, 2)
    assert scored.tie_seed is None


def test_predeclared_horizon_and_score_counts_are_checked():
    plan = AuditPlan(2, 2, 2, (1,))
    with pytest.raises(ValueError, match="expected 2 audit batches"):
        score_horizon((1, 2), ((1, 2),), plan, horizon=2)
    with pytest.raises(ValueError, match="expected 1 audit batches"):
        score_horizon((1, 2), ((1, 2), (1, 2)), plan, horizon=1)
    with pytest.raises(ValueError, match="score lengths must match"):
        score_horizon((1, 2), ((1, 2), (1,)), plan, horizon=2)
    with pytest.raises(ValueError, match="score lengths must match"):
        score_horizon((1, 2, 3), ((1, 2),), plan, horizon=1)
    with pytest.raises(ValueError, match="horizon must be positive"):
        score_horizon((1, 2), (), plan, horizon=0)
