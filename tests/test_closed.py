from fractions import Fraction
from math import factorial

import pytest

from conformal_batch_audit import AuditPlan, ExactAudit, score_batch, score_closed_batch
from validation.r1_examples import examples


def test_closed_endpoint_bound_dominates_every_tie_permutation():
    audit = ExactAudit(AuditPlan(3, 2, 4, (2, 3)))
    calibration = [0, 1, 1]
    batch = [2, 1, 0, 1]
    result = score_closed_batch(audit, calibration, batch)
    assert result.misses == (1, 0, 0, 0)
    assert result.threshold == 1 and result.tied_audit_count == 2
    assert result.p_count == audit.count_tails[1]
    for code in range(factorial(4)):
        randomized = score_batch(calibration, batch, 2, tie_seed=code)
        assert result.p_product_bound >= audit.evaluate(randomized.misses).p_product


def test_closed_endpoint_modes_agree_when_no_audit_score_ties_the_cutoff():
    audit = ExactAudit(AuditPlan(3, 2, 4, (2, 3)))
    result = score_closed_batch(audit, [0, 1, 1], [2, 3, 0, 0])
    assert result.tied_audit_count == 0
    assert result.p_product_bound == audit.evaluate(result.misses).p_product


def test_all_tied_scores_are_closed_endpoint_hits():
    audit = ExactAudit(AuditPlan(3, 2, 4, (2, 3)))
    result = score_closed_batch(audit, [0] * 3, [0] * 4)
    assert result.misses == (0, 0, 0, 0)
    assert result.p_count == result.p_product_bound == 1


def test_reviewed_rank_tie_counterexample_and_conservative_size():
    shown = examples()["closed_endpoint_null"]
    assert shown["unsafe_strict_labels_with_randomized_null"]["value"] == pytest.approx(0.0509333876094)
    conservative = Fraction(shown["closed_endpoint_product_bound_size"]["exact"])
    assert conservative <= Fraction(1, 20)


def test_closed_endpoints_reject_unmatched_plan_sizes():
    audit = ExactAudit(AuditPlan(3, 2, 4, (2, 3)))
    with pytest.raises(ValueError, match="match the audit plan"):
        score_closed_batch(audit, [0] * 3, [0] * 3)


@pytest.mark.parametrize("positions, extra", [({1, 2, 3, 8}, 40), ({1, 17, 18, 19}, 5)])
def test_product_alarm_can_reverse_with_one_additional_miss(positions, extra):
    audit = ExactAudit(AuditPlan(39, 36, 40, (4, 7)))
    before = audit.evaluate(int(i in positions) for i in range(1, 41))
    after = audit.evaluate(int(i in positions | {extra}) for i in range(1, 41))
    alpha = Fraction(1, 20)
    assert before.window == after.window
    assert before.p_product <= alpha < after.p_product
    assert before.p_count > after.p_count
    assert before.p_scan < after.p_scan
