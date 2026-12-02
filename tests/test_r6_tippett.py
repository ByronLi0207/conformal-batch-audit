from fractions import Fraction

from conformal_batch_audit import AuditPlan, ExactAudit

from validation.r2_study import pvalue_mass
from validation.r6_tippett import ALPHA, comparison, cutoff_bracket, null_size


def test_tippett_conditional_integration_has_independent_uniform_null():
    audit = ExactAudit(AuditPlan(4, 3, 5, (2, 3)))
    scan_masses = tuple(dict(pvalue_mass(row.values())) for row in audit.scan_tails)
    for cutoff in (Fraction(1, 19), Fraction(3, 8), Fraction(9, 11)):
        assert null_size(cutoff, audit.count_tails, audit.count_mass, scan_masses) == cutoff * (2 - cutoff)


def test_tippett_exact_power_bounds_reproduce_reviewed_contrasts():
    lower, upper = cutoff_bracket(ALPHA)
    assert lower * (2 - lower) <= ALPHA <= upper * (2 - upper)
    assert upper - lower <= Fraction(1, 10 ** 40)
    data = comparison()
    assert data["power"]["contiguous"]["tippett"] == data["power"]["interrupted"]["tippett"]
    contiguous = data["power"]["contiguous"]
    assert contiguous["product"] < contiguous["tippett"][0] < contiguous["tippett"][1]
    assert Fraction(7056, 10_000) < contiguous["tippett"][0] < Fraction(7057, 10_000)
    separated = data["power"]["separated"]
    assert separated["minimum"] < separated["tippett"][0] < separated["product"]
