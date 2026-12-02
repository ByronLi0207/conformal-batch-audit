from fractions import Fraction

import pytest

from conformal_batch_audit import AuditPlan, ExactAudit
from validation.r4_dependence import ar_scores, ordering_stress


def test_each_ar_switch_controls_only_its_prespecified_transitions():
    innovations = (1.0, 1.0, 1.0, 1.0)
    assert ar_scores(innovations, 2, (0.6, 0.0, 0.0)) == pytest.approx([1, 1.4, 1, 1])
    assert ar_scores(innovations, 2, (0.0, 0.6, 0.0)) == pytest.approx([1, 1, 1.4, 1])
    assert ar_scores(innovations, 2, (0.0, 0.0, 0.6)) == pytest.approx([1, 1, 1, 1.4])


def test_score_ordering_inflates_scan_without_changing_count():
    audit = ExactAudit(AuditPlan(39, 36, 40, (4, 7)))
    level = Fraction(1, 20)
    report = ordering_stress(audit, level)
    count_rate = audit.null_size("count", level)
    assert Fraction(report["ordered_by_score"]["count"]["exact"]) == count_rate
    assert Fraction(report["exchangeable"]["count"]["exact"]) == count_rate
    assert f"{report['ordered_by_score']['product']['value']:.2%}" == "67.46%"
    assert Fraction(report["exchangeable"]["product"]["exact"]) == audit.null_size("product", level)
