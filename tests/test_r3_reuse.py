from fractions import Fraction
from itertools import combinations, permutations, product

from conformal_batch_audit import AuditPlan, ExactAudit, calibrate_horizon
from conformal_batch_audit.horizon import _HorizonNull
from validation.r3_reuse import render, results


def test_shared_calibration_matches_independent_rank_enumeration():
    plan = AuditPlan(2, 2, 3, (2,))
    audit = ExactAudit(plan)
    cutoff = Fraction(1, 3)
    decisions = {word: audit.evaluate(word).p_product <= cutoff
                 for word in product((0, 1), repeat=plan.batch_size)}
    # Every pooled rank may occupy either calibration position or any of
    # six labeled audit positions. Calibration order within its pair is immaterial.
    pooled = tuple(range(8))
    alarms = trials = 0
    for calibration in combinations(pooled, plan.n_calibration):
        for observed in permutations(set(pooled) - set(calibration)):
            word = tuple(int(rank > max(calibration)) for rank in observed)
            alarms += decisions[word[:3]] or decisions[word[3:]]
            trials += 1
    actual = _HorizonNull(audit, 2).size_at(cutoff)
    assert actual == Fraction(alarms, trials)
    assert 0 < actual < 1


def test_planned_cutoff_is_largest_feasible_support_level():
    plan = AuditPlan(39, 36, 40, (4, 7))
    audit = ExactAudit(plan)
    target = Fraction(1, 20)
    single = _HorizonNull(audit, 1).size_at(target)
    assert single == audit.null_size("product", target)
    batches = 10
    null = _HorizonNull(audit, batches)
    reused = null.size_at(target)
    cutoff, size = calibrate_horizon(audit, horizon=batches, alpha=target)
    next_cutoff = min(p for p in audit.joint_tails["product"].values() if p > cutoff)
    assert target < reused < 1 - (1 - single) ** batches
    assert size <= target < null.size_at(next_cutoff)


def test_report_preserves_exact_boundary_and_quantifies_independent_ties():
    data = results()
    ten_batches = data["horizons"][-1]
    cutoff = Fraction(63827324203277, 10241705193689200)
    assert Fraction(ten_batches["planned_product_cutoff"]["exact"]) == cutoff
    assert f"`{cutoff}`" in render(data)
    examples = data["ten_batch_counterexample"]
    assert examples["rounded_cutoff"] == "0.0062320993"
    rounded_risk = Fraction(examples["rounded_cutoff_risk"]["exact"])
    assert f"{float(rounded_risk):.2%}" == "4.23%"
    assert rounded_risk < Fraction(ten_batches["planned_shared_risk"]["exact"])
    independent = Fraction(examples["independent_all_tied_risk"]["exact"])
    assert independent == 1 - (1 - cutoff) ** 10
    assert independent > Fraction(1, 20)
