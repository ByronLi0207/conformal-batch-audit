from collections import Counter
from fractions import Fraction
from itertools import product
from math import comb

from conformal_batch_audit import AuditPlan, ExactAudit
from validation.r2_study import cluster_tails, gap_chain_length
from validation.r3_power import exact_shift_power, mix_tails, shift_word_mass


def test_pooled_run_masses_match_independent_null_enumeration():
    audit = ExactAudit(AuditPlan(9, 8, 6, (2, 3)))
    for gap in (0, 1):
        expected = Counter()
        tails = tuple(cluster_tails(6, k, gap) for k in range(7))
        for word in product((0, 1), repeat=6):
            positions = tuple(i for i, bit in enumerate(word) if bit)
            k = len(positions)
            p = tails[k][gap_chain_length(positions, gap)]
            expected[p] += audit.count_mass[k] / comb(6, k)
        assert mix_tails(audit.count_mass, tails) == expected


def test_shifted_word_mass_integrates_one_uniform_calibration_score():
    plan = AuditPlan(1, 1, 2, (1,))
    # The first score is a square root of a uniform. Integrate q^2 q,
    # q^2 (1-q), (1-q^2) q and (1-q^2) (1-q) against uniform q.
    expected = [Fraction(1, 4), Fraction(1, 12), Fraction(1, 4), Fraction(5, 12)]
    assert [
        shift_word_mass(plan, 1, a, b, 2)
        for a, b in product((0, 1), repeat=2)
    ] == expected


def test_exhaustive_likelihood_rule_has_exact_size_and_known_power():
    audit = ExactAudit(AuditPlan(1, 1, 2, (1,)))
    alpha = Fraction(1, 20)
    # Randomizing the shifted position leaves 11 as the unique highest ratio.
    evidence = exact_shift_power(audit, alpha, 2, {"block": ((1,), 0)}, likelihood_reference="block")
    assert set(evidence["power"]["null"].values()) == {alpha}
    assert evidence["likelihood_boundary"] == {
        "ratio": Fraction(5, 4), "reject_at_boundary": Fraction(3, 20),
    }
    assert evidence["power"]["block"]["likelihood"] == Fraction(1, 16)
    assert evidence["power"]["block"]["likelihood"] == max(evidence["power"]["block"].values())
