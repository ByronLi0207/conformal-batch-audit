from collections import Counter
from fractions import Fraction

from validation.r5_rank_scan import rank_order_statistics, rank_permutation_mass, rank_power


def test_short_rank_scan_matches_manual_adjacency_count():
    # With width two, ranks two and three touch in four of the six
    # permutations. Those words attain the smallest fixed-window tail.
    statistics = Counter(raw for _, raw in rank_order_statistics(3, (2,)))
    assert statistics == {Fraction(1, 3): 4, Fraction(2, 3): 2}


def test_shifted_rank_order_probability_matches_two_exponential_races():
    # Bit zero indicates that the largest score came from the shifted row.
    assert rank_permutation_mass(2, 1, 0b01, 3) == Fraction(3, 4)
    assert rank_permutation_mass(2, 1, 0b10, 3) == Fraction(1, 4)
    assert rank_permutation_mass(2, 2, 0b11, 3) == Fraction(1, 2)


def test_rank_power_matches_two_shifted_neighbors_in_three_positions():
    orders = list(rank_order_statistics(3, (2,)))
    boundary = (Fraction(1, 3), Fraction(3, 40))
    # In either translation the middle score is shifted. A failing
    # adjacency occurs when the middle score is last in descending order.
    # Its two orderings have masses (3/7)(1/4) and (1/7)(1/2).
    expected = (1 - Fraction(5, 28)) * boundary[1]
    assert rank_power(orders, ((0, 1), (1, 2)), 3, 3, boundary) == expected
