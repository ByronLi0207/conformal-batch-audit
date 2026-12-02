from fractions import Fraction
from itertools import combinations, permutations

from validation.r6_pooled_ranks import comparison, rank_probabilities, rank_sum_cuts


def test_rank_prefix_masses_match_exhaustive_labeled_orders():
    n, size, degree = 2, 3, 3
    total = n + size
    widths = (2, 3)
    cutoff = Fraction(1, 5)
    rank_sums = {width: [sum(subset) for subset in combinations(range(1, total + 1), width)]
                 for width in widths}
    layouts = {"null": ((),), "one_shift": ((0,), (1,), (2,)), "two_shifts": ((0, 1), (1, 2))}
    actual = rank_probabilities(n, size, degree, rank_sum_cuts(total, widths, cutoff), layouts)

    expected = {}
    for name, placements in layouts.items():
        strict, boundary = Fraction(0), Fraction(0)
        for shifted in placements:
            rates = [degree if position in shifted else 1 for position in range(total)]
            total_mass = Fraction(0)
            for order in permutations(range(total)):
                ranks = [0] * size
                mass = Fraction(1)
                remaining = sum(rates)
                for index, position in enumerate(order):
                    mass *= Fraction(rates[position], remaining)
                    remaining -= rates[position]
                    if position < size:
                        ranks[position] = total - index
                total_mass += mass

                local_tails = []
                for width, sums in rank_sums.items():
                    for start in range(size - width + 1):
                        observed = sum(ranks[start:start + width])
                        tail_count = sum(value >= observed for value in sums)
                        local_tails.append(Fraction(tail_count, len(sums)))
                statistic = min(local_tails)
                if statistic < cutoff:
                    strict += mass
                elif statistic == cutoff:
                    boundary += mass
            assert total_mass == 1
        expected[name] = strict / len(placements), boundary / len(placements)

    assert all(strict > 0 and boundary > 0 for strict, boundary in expected.values())
    assert actual == expected


def test_reference_design_has_exact_size_and_recovers_pooled_rank_advantage_for_one_block():
    data = comparison()
    assert data["null_strict_assignments"] == 3_812_346_080
    assert data["null_boundary_assignments"] == 1_212_637_600
    assert data["power"]["null"]["pooled_rank_scan"] == Fraction(1, 20)
    contiguous = data["power"]["contiguous"]
    assert contiguous["product"] < contiguous["pooled_rank_scan"]
    assert Fraction(18_216, 100_000) < contiguous["pooled_rank_scan"] < Fraction(18_217, 100_000)
    separated = data["power"]["separated"]
    assert separated["pooled_rank_scan"] < separated["product"]
