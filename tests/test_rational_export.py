from fractions import Fraction
from math import comb

from conformal_batch_audit import AuditPlan, ExactAudit


def test_export_tables_keeps_oversized_values_and_lookup_keys_exact() -> None:
    n, m = 10**13 - 1, 431
    audit = ExactAudit(AuditPlan(n, n, m, (1,)))
    tables = audit.export_tables()
    expected_product = Fraction(1, comb(n + m, m))
    expected_iid = Fraction(1, (n + 1)**m)
    product_key = tables["count_tails"][-1]
    iid_tail = tables["iid_tails"][-1]

    for encoded, expected in ((product_key, expected_product), (iid_tail, expected_iid)):
        numerator, denominator = encoded.split("/")
        assert numerator.startswith("0x") and denominator.startswith("0x")
        assert Fraction(int(numerator, 0), int(denominator, 0)) == expected
    assert tables["joint_tails"]["product"][product_key] == product_key
    assert tables["count_tails"][0] == "1"
