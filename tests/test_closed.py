from fractions import Fraction
from itertools import combinations, permutations, product

import pytest

from conformal_batch_audit import AuditPlan, ExactAudit, score_batch, score_closed_batch
from conformal_batch_audit.closed import _closed_fusion_bounds
from validation.r1_examples import examples
from validation.r5_closed import _paired_acceptance_count, minimum_comparison, product_comparison


@pytest.mark.parametrize("rank", [4, 5])
def test_closed_endpoint_bound_equals_maximum_over_labeled_permutations(rank):
    audit = ExactAudit(AuditPlan(5, rank, 8, (2, 3, 4)))
    calibration = [0, 0, 0, 1, 1]
    batch = [0, 0, 0, 2, 0, 2, 1, 1]
    result = score_closed_batch(audit, calibration, batch)
    assert result.misses == (0, 0, 0, 1, 0, 1, 0, 0)
    assert result.threshold == 1 and result.tied_audit_count == 2
    assert result.p_count == audit.count_tails[2]
    assert result.calibration_method == "max-completion"
    candidates = {}
    tied_calibrators = ("first calibration", "second calibration")
    for order in permutations((*tied_calibrators, 6, 7)):
        calibrator_positions = sorted(order.index(label) for label in tied_calibrators)
        cutoff = calibrator_positions[rank - 4]
        labels = (int(order.index(6) > cutoff), int(order.index(7) > cutoff))
        candidates[labels] = audit.evaluate(result.misses[:6] + labels).p_product
    assert result.p_product_bound == max(candidates.values())
    if rank == 4:
        assert result.p_product_bound == candidates[0, 1]
        assert result.p_product_bound > max(candidates[0, 0], candidates[1, 1])


def test_closed_endpoint_modes_agree_when_no_audit_score_ties_the_cutoff():
    audit = ExactAudit(AuditPlan(3, 2, 4, (2, 3)))
    result = score_closed_batch(audit, [0, 1, 1], [2, 3, 0, 0])
    assert result.tied_audit_count == 0
    assert result.calibration_method == "no-audit-ties"
    assert result.p_product_bound == audit.evaluate(result.misses).p_product


def test_all_tied_scores_are_closed_endpoint_hits():
    audit = ExactAudit(AuditPlan(3, 2, 4, (2, 3)))
    result = score_closed_batch(audit, [0] * 3, [0] * 4)
    assert result.misses == (0, 0, 0, 0)
    assert result.p_count == result.p_product_bound == 1


def test_closed_endpoint_bound_keeps_the_cluster_alarm_with_one_tie():
    audit = ExactAudit(AuditPlan(39, 36, 40, (4, 7)))
    calibration = range(1, 40)
    batch = [37 if 14 <= position <= 19 else 0 for position in range(1, 41)]
    batch[19] = 36
    result = score_closed_batch(audit, calibration, batch)

    pvalues = []
    for code in range(2):
        completion = score_batch(calibration, batch, audit.plan, tie_seed=code)
        assert completion.misses[19] == code
        pvalues.append(audit.evaluate(completion.misses).p_product)
    assert pvalues == [
        Fraction(591875634602496, 13361712659631693665),
        Fraction(19162172591, 44058280459170670),
    ]
    old_bound = max(p for value, p in audit.joint_tails["product"].items()
                    if value <= result.p_count)
    assert result.calibration_method == "max-completion"
    assert result.p_product_bound == max(pvalues) < Fraction(1, 20) < old_bound


def test_closed_bounds_remove_the_twelve_tie_cutoff():
    audit = ExactAudit(AuditPlan(39, 36, 40, (4, 7)))
    calibration = [0] * 39
    expected = Fraction(110863790086013, 10241705193689200)
    for ties in (12, 13):
        batch = [1] * 4 + [-1] * 36
        for position in range(12, 12 + 2 * ties, 2):
            batch[position] = 0
        result = score_closed_batch(audit, calibration, batch)
        assert result.tied_audit_count == ties
        assert result.p_product_bound == expected < Fraction(1, 20)
        assert result.calibration_method == "max-completion"


@pytest.mark.parametrize("windows", [(1,), (2, 4), (2, 3, 6), (6,)])
def test_closed_fusion_bounds_match_all_small_completions(windows):
    audit = ExactAudit(AuditPlan(5, 3, 6, windows))
    for pattern in product((0, 1, 2), repeat=6):
        strict = tuple(int(bit == 1) for bit in pattern)
        tied = tuple(i for i, bit in enumerate(pattern) if bit == 2)
        word = list(strict)
        expected = dict.fromkeys(("product", "min"), Fraction(0))
        for assignments in product((0, 1), repeat=len(tied)):
            for i, value in zip(tied, assignments):
                word[i] = value
            result = audit.evaluate(word)
            expected["product"] = max(expected["product"], result.p_product)
            expected["min"] = max(expected["min"], result.p_min)
        assert _closed_fusion_bounds(audit, strict, tied, methods=("product", "min")) == expected


def test_reviewed_rank_tie_counterexample_and_conservative_size():
    shown = examples()["closed_endpoint_null"]
    assert shown["unsafe_strict_labels_with_randomized_null"]["value"] == pytest.approx(0.0509333876094)
    conservative = Fraction(shown["closed_endpoint_product_bound_size"]["exact"])
    assert conservative <= Fraction(1, 20)


def test_marked_word_acceptance_dp_matches_direct_enumeration():
    size, misses = 8, 2
    caps = ((2, 1, 1), (3, 1, 2))
    expected = 0
    for used in combinations(range(size), misses):
        strict = [int(i in used) for i in range(size)]
        for mark in set(range(size)) - set(used):
            completion = strict.copy()
            completion[mark] = 1
            expected += all(
                sum(strict[start:start + width]) <= lower and
                sum(completion[start:start + width]) <= upper
                for width, lower, upper in caps for start in range(size - width + 1)
            )
    assert 0 < expected < 168
    assert _paired_acceptance_count(size, misses, caps) == expected


def test_r5_closed_comparisons_reproduce_reviewed_null_rates():
    product = product_comparison()
    minimum = minimum_comparison()
    assert product["split_tie_conditional_both_flag"]["exact"] == "281402/16313115"
    assert product["old_hybrid_count_envelope_size"]["exact"] == "1795395097737/41297198361650"
    assert product["completion_maximum_size"]["exact"] == "1856934338313/41297198361650"
    assert minimum["unsafe_strict_size"]["exact"] == "8/63"
    assert minimum["completion_maximum_size"]["exact"] == "0"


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
