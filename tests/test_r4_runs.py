from collections import Counter, defaultdict
from fractions import Fraction
from itertools import groupby, product
from math import comb

from conformal_batch_audit import AuditPlan, ExactAudit
from validation.r2_study import attained_size, matched_boundary
from validation.r3_power import mix_tails
from validation.r4_runs import conditional_run_tails, run_count


def test_total_run_tails_and_pooled_size_match_independent_word_enumeration():
    m = 7
    audit = ExactAudit(AuditPlan(9, 8, m, (2, 3)))
    words = defaultdict(Counter)
    for word in product((0, 1), repeat=m):
        counted = sum(1 for _ in groupby(word))
        assert run_count(word) == counted
        words[sum(word)][counted] += 1

    tails = tuple(conditional_run_tails(m, k) for k in range(m + 1))
    pooled_oracle = Counter()
    for k, row in enumerate(tails):
        for r, expected in enumerate(row):
            conditional_tail = Fraction(sum(n for count, n in words[k].items() if count <= r),
                                        comb(m, k))
            assert expected == conditional_tail
            if words[k][r]:
                pooled_oracle[conditional_tail] += audit.count_mass[k] * words[k][r] / comb(m, k)
    pooled = mix_tails(audit.count_mass, (tuple(p for p in row if p) for row in tails))
    assert pooled == pooled_oracle
    alpha = Fraction(1, 20)
    assert attained_size(pooled_oracle.items(), matched_boundary(pooled, alpha)) == alpha
