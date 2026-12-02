from collections import Counter
from fractions import Fraction
from itertools import product
from math import comb

from conformal_batch_audit import AuditPlan, ExactAudit
from validation.r2_study import (
    MatchedRules,
    bit_word,
    cluster_tails,
    gap_chain_length,
    marginal_scan_mass,
    replay_discordances,
)


def test_scan_null_mixture_matches_independent_word_enumeration():
    audit = ExactAudit(AuditPlan(9, 8, 6, (2, 3)))
    expected = Counter()
    for word in product((0, 1), repeat=6):
        k = sum(word)
        expected[audit.evaluate(word).p_scan] += audit.count_mass[k] / comb(6, k)
    assert marginal_scan_mass(audit) == expected
    rules = MatchedRules(audit, Fraction(1, 20))
    assert set(rules.matched_sizes().values()) == {Fraction(1, 20)}
    assert len(set(rules.marginal_scan_size_by_count())) > 1


def test_longest_chain_tails_match_word_enumeration():
    for m in range(1, 8):
        for allowed_gap in (0, 1):
            groups = [[] for _ in range(m + 1)]
            for word in product((0, 1), repeat=m):
                positions = [i for i, bit in enumerate(word) if bit]
                split = [i for i in range(1, len(positions))
                         if positions[i] - positions[i - 1] > allowed_gap + 1]
                brute = max((right - left for left, right in zip(
                    [0, *split], [*split, len(positions)]
                )), default=0)
                assert gap_chain_length(positions, allowed_gap) == brute
                groups[len(positions)].append(brute)
            for k, lengths in enumerate(groups):
                assert cluster_tails(m, k, allowed_gap) == tuple(
                    Fraction(sum(length >= limit for length in lengths), len(lengths))
                    for limit in range(k + 1)
                )


def test_reference_power_and_rare_discordances():
    audit = ExactAudit(AuditPlan(39, 36, 40, (4, 7)))
    rules = MatchedRules(audit, Fraction(1, 20))
    exact = rules.exact_pattern_power(1, 0)
    ordinary = exact["ordinary"]
    matched = exact["matched"]
    assert ordinary["product"] - ordinary["scan_conditional"] == audit.count_tails[19]
    assert round(float(100 * (ordinary["product"] - ordinary["scan_conditional"])), 5) == 0.00666
    assert round(float(100 * matched["scan_conditional"]), 2) == 73.58
    assert round(float(100 * matched["scan_marginal"]), 2) == 71.20
    assert rules.scan_boundary[0] == Fraction(19, 130)
    assert set(rules.matched_sizes().values()) == {Fraction(1, 20)}
    interrupted = rules.exact_pattern_power(2, 1)["matched"]
    separated = rules.exact_pattern_power(2, 8)["matched"]
    assert matched["count"] == interrupted["count"] == separated["count"] == Fraction(1, 20)
    assert matched["gap_chain"] == interrupted["gap_chain"] > separated["gap_chain"]
    assert matched["longest_run"] > interrupted["longest_run"] == separated["longest_run"]
    assert separated["scan_marginal"] > separated["scan_conditional"]
    result = replay_discordances()
    assert (result["replicates"], result["product_only"], result["scan_only"]) == (20000, 2, 0)
    assert 0.00031 < result["discordance_upper_95"] < 0.00032


def test_partition_places_same_signal_count():
    signal = [1, 0, 1, 1]
    background = [0, 1, 1, 0, 0, 1]
    contiguous = bit_word(signal, background, (4,), 0, 2)
    separated = bit_word(signal, background, (2, 2), 3, 1)
    assert contiguous == (0, 1, 1, 0, 1, 1, 1, 0, 0, 1)
    assert separated == (0, 1, 0, 1, 1, 0, 1, 1, 0, 1)
    assert sum(contiguous) == sum(separated) == sum(signal) + sum(background)
