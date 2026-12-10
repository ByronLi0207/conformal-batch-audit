from fractions import Fraction
from itertools import combinations, product
from math import comb
from numbers import Integral, Real

import pytest

from conformal_batch_audit import AuditPlan, ExactAudit, score_batch, score_closed_batch


def rank_oracle(n, q, m):
    """Allocate the pooled ranks to both groups and count threshold crossings."""
    counts = [0] * (m + 1)
    for calibration in combinations(range(n + m), n):
        threshold = calibration[q - 1]
        k = sum(i > threshold and i not in calibration for i in range(n + m))
        counts[k] += 1
    return [Fraction(count, comb(n + m, n)) for count in counts]


def binary_oracle(n, q, m, widths):
    """Enumerate all words and rank their local, scan, and joint statistics."""
    words = tuple(product((0, 1), repeat=m))
    mass = rank_oracle(n, q, m)
    totals = {word: sum(word) for word in words}
    groups = [[word for word in words if totals[word] == k] for k in range(m + 1)]
    probability = {
        word: mass[totals[word]] / len(groups[totals[word]]) for word in words
    }
    local = {}
    best = {}
    for group in groups:
        for word in group:
            local[word], width, start, observed = min(
                (
                    Fraction(
                        sum(sum(other[:width]) >= sum(word[start:start + width]) for other in group),
                        len(group),
                    ),
                    width,
                    start,
                    sum(word[start:start + width]),
                )
                for width in widths
                for start in range(m - width + 1)
            )
            best[word] = (start + 1, start + width, observed)
    count_p = {word: sum(mass[totals[word]:]) for word in words}
    scan_p = {
        word: Fraction(sum(local[other] <= local[word] for other in groups[totals[word]]),
                       len(groups[totals[word]]))
        for word in words
    }
    raw_product = {word: count_p[word] * scan_p[word] for word in words}
    raw_min = {word: min(count_p[word], scan_p[word]) for word in words}
    for word in words:
        joint_product = sum(probability[other] for other in words if raw_product[other] <= raw_product[word])
        joint_min = sum(probability[other] for other in words if raw_min[other] <= raw_min[word])
        yield word, probability[word], best[word], count_p[word], scan_p[word], joint_product, joint_min


@pytest.mark.parametrize("rank", [1, 3, 5])
def test_exact_count_mass_agrees_with_rank_enumeration(rank):
    audit = ExactAudit(AuditPlan(5, rank, 5, (2, 3)))
    expected = rank_oracle(5, rank, 5)
    assert tuple(audit.count_tails) == tuple(sum(expected[k:]) for k in range(6))


@pytest.mark.parametrize("widths", [(1,), (2, 3), (2, 4, 6), (6,)])
def test_every_binary_word_agrees_with_independent_oracle(widths):
    audit = ExactAudit(AuditPlan(5, 4, 6, widths))
    for word, _, window, count_p, scan_p, product_p, min_p in binary_oracle(5, 4, 6, widths):
        actual = audit.evaluate(word)
        assert actual.miss_count == sum(word)
        assert actual.window == window
        assert (actual.p_count, actual.p_scan, actual.p_product, actual.p_min) == (
            count_p, scan_p, product_p, min_p
        )


def test_null_sizes_and_boundaries_reproduce_full_word_enumeration():
    audit = ExactAudit(AuditPlan(5, 4, 6, (2, 4)))
    rows = [(audit.evaluate(word), mass) for word, mass, *_ in binary_oracle(5, 4, 6, (2, 4))]
    levels = [Fraction(0), Fraction(1, 20), Fraction(1, 5), Fraction(1)]
    for method in ("count", "scan", "product", "min", "iid"):
        attr = "p_" + method
        for level in levels:
            attained = sum(mass for result, mass in rows if getattr(result, attr) <= level)
            assert audit.null_size(method, level) == attained
            if method == "iid":
                continue
            randomized = Fraction(0)
            for result, mass in rows:
                k = result.miss_count if method == "scan" else None
                boundary, probability = audit.boundary(method, level, k)
                p = getattr(result, attr)
                randomized += mass if p < boundary else (mass * probability if p == boundary else 0)
            assert randomized == level


def test_pilot_calculation_recovers_published_examples():
    audit = ExactAudit(AuditPlan(39, 36, 40, (4, 7)))
    for positions, expected in [(set([3, 10, 17, 24, 31, 38]), 0.37468156195),
                                (set(range(14, 20)), 0.0000442963899673)]:
        result = audit.evaluate(int(i in positions) for i in range(1, 41))
        assert float(result.p_product) == pytest.approx(expected, rel=1e-9)
    assert float(audit.null_size("product", Fraction(1, 20))) == pytest.approx(0.04814576247)
    assert float(audit.null_size("iid", Fraction(1, 20))) == pytest.approx(0.10410767467)


@pytest.mark.parametrize("args", [
    (0, 1, 6, (3,)), (5, 0, 6, (3,)), (5, 6, 6, (3,)),
    (5, 4, 0, (3,)), (5, 4, 6, ()), (5, 4, 6, (0,)),
    (5, 4, 6, (7,)), (5, 4, 6, (2, 2)), (True, 1, 6, (3,)),
    (5, 4, 6, (2.5,)),
])
def test_plan_rejects_malformed_design(args):
    with pytest.raises((TypeError, ValueError)):
        AuditPlan(*args)


def test_binary_batch_and_null_controls_are_validated():
    audit = ExactAudit(AuditPlan(4, 3, 3, (2,)))
    for bad in [(0, 0), (0, 0, 2), (0, 0, 1.0), (0, 0, "1")]:
        with pytest.raises((TypeError, ValueError)):
            audit.evaluate(bad)
    for bad in [Fraction(-1), Fraction(2), float("nan")]:
        with pytest.raises((TypeError, ValueError)):
            audit.null_size("product", bad)
    with pytest.raises(ValueError):
        audit.null_size("bogus", Fraction(1, 20))
    with pytest.raises(ValueError):
        audit.boundary("scan", Fraction(1, 20))
    with pytest.raises(ValueError):
        audit.boundary("iid", Fraction(1, 20))


def test_external_real_probability_uses_exact_ratio_without_decimal_display_rounding():
    class RatioScalar:
        def as_integer_ratio(self):
            return ((1 << 60) - 1, 20 << 60)

        def __str__(self):
            return "0.05"

    Real.register(RatioScalar)
    audit = ExactAudit(AuditPlan(19, 19, 1, (1,)))
    assert audit.null_size("count", 0.05) == Fraction(1, 20)
    assert audit.null_size("count", RatioScalar()) == 0


def test_external_integral_probability_normalizes_fixed_width_terms_before_comparison():
    class FixedWidthInt:
        def __int__(self):
            return 1

        @property
        def numerator(self):
            return self

        @property
        def denominator(self):
            return self

        def __eq__(self, other):
            return 1 == other

        def __mul__(self, other):
            if other > (1 << 63) - 1:
                raise OverflowError("integer too large for the fixed-width representation")
            return other

        __rmul__ = __mul__

    Integral.register(FixedWidthInt)
    audit = ExactAudit(AuditPlan(39, 36, 40, (4, 7)))
    assert audit.null_size("product", FixedWidthInt()) == 1
    assert audit.boundary("count", FixedWidthInt()) == (Fraction(1), Fraction(1))


def test_maxima_reject_review_profile_with_attainable_scan_score():
    audit = ExactAudit(AuditPlan(39, 36, 40, (4, 7)))
    # A full-width block containing six misses cannot have zero misses in
    # every four-position window even though the raw scan tail is attainable.
    with pytest.raises(ValueError, match="jointly attainable"):
        audit.pvalues_for_maxima(6, (0, 6))


def test_maxima_reject_incompatibility_beyond_pairwise_checks():
    audit = ExactAudit(AuditPlan(5, 4, 8, (2, 5, 7)))
    # Each pair is independently possible at total four, but no single word
    # attains all three of these maxima. The legacy scan lookup accepted it.
    with pytest.raises(ValueError, match="jointly attainable"):
        audit.pvalues_for_maxima(4, (1, 2, 4))


@pytest.mark.parametrize("widths", [(2,), (2, 3, 5), (1, 3, 4, 6)])
def test_maxima_validation_matches_exhaustive_binary_words(widths):
    m = 6
    audit = ExactAudit(AuditPlan(5, 4, m, widths))
    expected = {}
    for word in product((0, 1), repeat=m):
        maxima = tuple(max(sum(word[i:i + w]) for i in range(m - w + 1)) for w in widths)
        result = audit.evaluate(word)
        expected[sum(word), maxima] = {
            key: getattr(result, "p_" + key) for key in ("count", "scan", "product", "min", "iid")
        }

    for k in range(m + 1):
        limits = [range(max(0, k - (m - w)), min(w, k) + 1) for w in widths]
        for maxima in product(*limits):
            if (k, maxima) in expected:
                assert audit.pvalues_for_maxima(k, maxima) == expected[k, maxima]
            else:
                with pytest.raises(ValueError):
                    audit.pvalues_for_maxima(k, maxima)


def test_scores_threshold_rank_and_exact_input_precision():
    v = 2 ** 54
    plan = AuditPlan(3, 2, 2, (1,))
    scored = score_batch([v, v + 1, v + 3], [v + 2, v], plan)
    assert scored.threshold == v + 1
    assert scored.misses == (1, 0)
    assert scored == score_batch([v, v + 1, v + 3], [v + 2, v], rank=2)


def test_mixed_float_subclass_and_integer_scores_at_binary64_precision_limit():
    class PromotingFloat(float):
        """Compare as binary64 even when the other operand is a large integer."""

        def __eq__(self, other):
            return float(self) == float(other)

        def __lt__(self, other):
            return float(self) < float(other)

        def __gt__(self, other):
            return float(self) > float(other)

    value = 2 ** 53
    cutoff = PromotingFloat(value)
    observed = [value + 1] * 3
    plan = AuditPlan(4, 4, 3, (3,))
    exact_audit = ExactAudit(plan)
    ordinary = score_batch([0, 1, 2, cutoff], observed, plan, tie_seed=0)
    closed = score_closed_batch(exact_audit, [0, 1, 2, cutoff], observed)
    assert ordinary.misses == closed.misses == (1, 1, 1)
    assert ordinary.threshold is closed.threshold is cutoff
    assert closed.tied_audit_count == 0
    assert closed.p_product_bound == exact_audit.evaluate(ordinary.misses).p_product == Fraction(1, 35)

    # Put the greater integer first to expose the same comparison in sorting.
    scored = score_batch([value + 1, cutoff], [value + 1], rank=1, tie_seed=0)
    assert scored.threshold is cutoff
    assert scored.misses == (1,)


def test_exact_audit_plan_cannot_be_replaced_after_tables_are_built():
    audit = ExactAudit(AuditPlan(4, 1, 3, (3,)))
    replacement = AuditPlan(4, 4, 3, (3,))
    assert audit.evaluate((1, 1, 1)).p_product == Fraction(4, 7)
    with pytest.raises(AttributeError):
        audit.plan = replacement
    assert audit.evaluate((1, 1, 1)).p_product == Fraction(4, 7)
    assert ExactAudit(replacement).evaluate((1, 1, 1)).p_product == Fraction(1, 35)


@pytest.mark.parametrize("windows", [(1,), (2,)])
def test_exact_audit_null_tables_are_read_only(windows):
    audit = ExactAudit(AuditPlan(1, 1, 2, windows))
    word = (1, 0)
    expected = audit.evaluate(word)
    joint = audit.joint_tails["product"]
    with pytest.raises(TypeError):
        joint[expected.p_count * expected.p_scan] = Fraction(0)
    with pytest.raises(TypeError):
        audit.joint_tails["product"] = {}
    with pytest.raises(TypeError):
        audit.scan_tails[0][Fraction(1)] = Fraction(0)
    with pytest.raises(TypeError):
        audit.local_tails[0][windows[0]] = ()
    for name in ("joint_tails", "scan_tails", "local_tails", "count_mass", "count_tails", "iid_tails"):
        with pytest.raises(AttributeError):
            setattr(audit, name, ())

    # Export callers can edit their own JSON-ready copy.
    exported = audit.export_tables()
    exported["joint_tails"]["product"].clear()
    assert audit.evaluate(word) == expected


@pytest.mark.parametrize("batch_size,windows", [(22, (21,)), (1_000, (4, 7, 14))])
def test_workspace_guard_precedes_inference_table_construction(monkeypatch, batch_size, windows):
    from conformal_batch_audit import core

    def reject_table_build(*_):
        pytest.fail("the guard should run before any inference table is built")

    monkeypatch.setattr(core, "_beta_binomial_mass", reject_table_build)
    with pytest.raises(ValueError, match="exact-workspace budget"):
        ExactAudit(AuditPlan(39, 36, batch_size, windows))


@pytest.mark.parametrize("windows", [(1,), (30_000,)])
def test_count_table_workspace_guard_applies_without_clustering(monkeypatch, windows):
    from conformal_batch_audit import core

    def reject_table_build(*_):
        pytest.fail("the guard should run before any inference table is built")

    monkeypatch.setattr(core, "_beta_binomial_mass", reject_table_build)
    with pytest.raises(ValueError, match=r"30,000 batch rows.*use a smaller batch"):
        ExactAudit(AuditPlan(60_000, 54_001, 30_000, windows))


def test_long_window_spanning_whole_batch_does_not_need_suffix_states():
    audit = ExactAudit(AuditPlan(4, 4, 22, (22,)))
    scored = audit.evaluate([1] * 22)
    assert scored.p_product == scored.p_count == Fraction(1, comb(26, 4))


@pytest.mark.parametrize("proper_widths", [(), (2, 3)])
def test_full_width_tail_is_lazy_and_does_not_enter_the_scan(monkeypatch, proper_widths):
    from conformal_batch_audit import core

    m = 8
    old_proper = ExactAudit(AuditPlan(5, 4, m, proper_widths)) if proper_widths else None
    original = core._local_tails

    def only_proper_width(m, k, width):
        assert width < m, "do not build a dense local tail for a full-batch window"
        return original(m, k, width)

    monkeypatch.setattr(core, "_local_tails", only_proper_width)
    if proper_widths:
        # Exercise the geometry preflight branch that needs compression.
        core.preflight_plan(AuditPlan(39, 36, 300, (14, 300)))
    audit = ExactAudit(AuditPlan(5, 4, m, (*proper_widths, m)))
    for word in product((0, 1), repeat=m):
        result = audit.evaluate(word)
        k = sum(word)
        maxima = tuple(max(sum(word[i:i + w]) for i in range(m - w + 1)) for w in proper_widths)
        assert audit.pvalues_for_maxima(k, (*maxima, k)) == {
            method: getattr(result, f"p_{method}")
            for method in ("count", "scan", "product", "min", "iid")
        }
        if old_proper is None:
            assert result.window == (1, m, k)
            assert result.p_scan == 1
            assert result.p_product == result.p_min == result.p_count
        else:
            assert result == old_proper.evaluate(word)

    full = audit.export_tables()
    for k, row in enumerate(audit.local_tails):
        expected = (Fraction(1),) * (k + 1) + (Fraction(0),) * (m - k)
        assert tuple(row[m]) == expected
        assert row[m] == expected
        assert row[m][k] == 1
        assert row[m][-1] == (1 if k == m else 0)
        assert row[m][::-2] == expected[::-2]
        assert full["local_tails"][k][str(m)] == list(map(str, expected))

    expected_without_local = {key: value for key, value in full.items() if key != "local_tails"}
    assert audit.export_tables(include_local_tails=False) == expected_without_local
    with pytest.raises(ValueError, match="inconsistent with batch miss count"):
        audit.pvalues_for_maxima(0, (*(0 for _ in proper_widths), 1))


def test_workspace_preflight_accounts_for_automaton_compression():
    from conformal_batch_audit.core import preflight_plan

    # The uncompressed capacity exceeds the workspace budget in this design.
    preflight_plan(AuditPlan(39, 36, 300, (14,)))


def test_plan_bound_scoring_rejects_the_wrong_calibration_size():
    calibration = range(1, 80)
    observed = [80]
    assumed = AuditPlan(39, 39, 1, (1,))
    actual = AuditPlan(79, 39, 1, (1,))
    with pytest.raises(ValueError, match="match the audit plan"):
        score_batch(calibration, observed, assumed)

    scored = score_batch(calibration, observed, actual)
    assert scored.misses == (1,)
    assert ExactAudit(actual).evaluate(scored.misses).p_count == Fraction(41, 80)
    assert ExactAudit(assumed).evaluate(scored.misses).p_count == Fraction(1, 40)


def test_plan_bound_scoring_rejects_the_wrong_audit_size():
    with pytest.raises(ValueError, match="match the audit plan"):
        score_batch([0, 1, 2], [3], AuditPlan(3, 2, 2, (1,)))


def test_random_tie_order_is_replayable_and_uniform_over_codes():
    threshold_scores = [1, 1]
    audit_scores = [1, 1]
    observed = {}
    for seed in range(24):
        item = score_batch(threshold_scores, audit_scores, 1, tie_seed=seed)
        assert item.threshold == 1 and item.tie_seed == seed
        observed[item.misses] = observed.get(item.misses, 0) + 1
    assert observed == {(1, 1): 12, (1, 0): 4, (0, 1): 4, (0, 0): 4}
    sample = score_batch(threshold_scores, audit_scores, 1)
    assert sample.tie_seed is not None
    assert score_batch(threshold_scores, audit_scores, 1, tie_seed=sample.tie_seed) == sample


@pytest.mark.parametrize("calibration,test,rank", [
    ([], [1], 1), ([1], [], 1), ([1], [2], 0), ([1], [2], 2),
    ([float("inf")], [1], 1), ([1], [float("nan")], 1), ([1], ["2"], 1),
])
def test_score_validation(calibration, test, rank):
    with pytest.raises((TypeError, ValueError)):
        score_batch(calibration, test, rank)


def test_compressed_automaton_merges_only_equivalent_suffixes():
    from conformal_batch_audit.core import _compress_transitions

    groups, compressed = _compress_transitions(((0, 2), (1, 2), (-1, 2), (2, 3)))
    # The first two states accept the same possible continuations. The other
    # transitions remain distinct because the timing of rejection differs.
    assert groups[0] == groups[1]
    assert len(set(groups)) == len(compressed) == 3
    assert compressed[groups[2]] == (-1, groups[2])


def test_cap_normalization_preserves_bounded_word_counts():
    from conformal_batch_audit.core import _cap_signature, _capped_counts, _maximum_capped_count

    m = 8
    widths = (2, 3, 5, 8)
    for caps in product(range(3), range(4), range(6), range(9)):
        signature = _cap_signature(widths, caps)
        expected = [0] * (m + 1)
        for bits in product((0, 1), repeat=m):
            if all(
                sum(bits[i:i + w]) <= cap
                for w, cap in zip(widths, caps)
                for i in range(m - w + 1)
            ):
                expected[sum(bits)] += 1
        assert _capped_counts(m, signature) == tuple(expected)
        assert _maximum_capped_count(m, signature) == max(k for k, count in enumerate(expected) if count)
