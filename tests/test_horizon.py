from collections import Counter
from fractions import Fraction
from itertools import permutations
from math import factorial

import pytest

import conformal_batch_audit
from conformal_batch_audit import AuditPlan, ExactAudit, score_horizon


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


def test_horizon_calibration_matches_independent_rank_enumeration():
    audit = ExactAudit(AuditPlan(2, 2, 2, (1,)))
    first_alert = Counter()
    for ranks in permutations(range(6)):
        cutoff = max(ranks[:2])
        first = audit.evaluate(tuple(int(rank > cutoff) for rank in ranks[2:4])).p_product
        second = audit.evaluate(tuple(int(rank > cutoff) for rank in ranks[4:])).p_product
        first_alert[min(first, second)] += 1

    levels = (Fraction(0), *sorted(audit.joint_tails["product"].values()))
    risks = {level: Fraction(sum(count for p, count in first_alert.items() if p <= level), factorial(6))
             for level in levels}
    for alpha in (Fraction(0), Fraction(1, 4), Fraction(1, 3), Fraction(3, 4), Fraction(1)):
        exact = conformal_batch_audit.calibrate_horizon(audit, horizon=2, alpha=alpha)
        cutoff = max(level for level, risk in risks.items() if risk <= alpha)
        assert exact.cutoff == cutoff
        assert exact.attained_size == risks[cutoff]


def test_horizon_calibration_validates_inputs_and_recovers_single_batch_size():
    audit = ExactAudit(AuditPlan(39, 36, 40, (4, 7)))
    alpha = Fraction(1, 20)
    single = conformal_batch_audit.calibrate_horizon(audit, horizon=1, alpha=alpha)
    assert single.cutoff == single.attained_size == audit.null_size("product", alpha)
    with pytest.raises(ValueError, match="horizon must be positive"):
        conformal_batch_audit.calibrate_horizon(audit, horizon=0, alpha=alpha)
    with pytest.raises(TypeError, match="horizon"):
        conformal_batch_audit.calibrate_horizon(audit, horizon=True, alpha=alpha)
    with pytest.raises(ValueError, match="alpha must be between"):
        conformal_batch_audit.calibrate_horizon(audit, horizon=2, alpha=Fraction(6, 5))
    with pytest.raises(ValueError, match="alpha must be between"):
        conformal_batch_audit.calibrate_horizon(audit, horizon=2, alpha=-alpha)
    with pytest.raises(TypeError, match="audit must be an ExactAudit"):
        conformal_batch_audit.calibrate_horizon(audit.plan, horizon=2, alpha=alpha)
