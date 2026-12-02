"""Reproduce the reviewed product decision reversals and closed-cutoff null."""

import argparse
from fractions import Fraction
import json
from math import comb
from pathlib import Path

from conformal_batch_audit import AuditPlan, ExactAudit, score_closed_batch


ALPHA = Fraction(1, 20)


def probability(value: Fraction) -> dict:
    return {"exact": str(value), "value": float(value)}


def conditional_product_size(audit: ExactAudit, k: int) -> Fraction:
    previous, rejection = Fraction(0), Fraction(0)
    for scan in audit.scan_tails[k].values():
        fusion = audit.count_tails[k] * scan
        if audit.joint_tails["product"][fusion] <= ALPHA:
            rejection += scan - previous
        previous = scan
    return rejection


def examples() -> dict:
    audit = ExactAudit(AuditPlan(39, 36, 40, (4, 7)))

    def describe(positions: set[int]) -> dict:
        row = audit.evaluate(int(index in positions) for index in range(1, 41))
        return {
            "positions": sorted(positions), "window": row.window,
            "product": probability(row.p_product), "count": probability(row.p_count),
            "scan": probability(row.p_scan), "flags": row.p_product <= ALPHA,
        }

    reversals = [
        {"before": describe(initial), "added": extra, "after": describe(initial | {extra})}
        for initial, extra in [({1, 2, 3, 8}, 40), ({1, 17, 18, 19}, 5)]
    ]
    for row in reversals:
        assert row["before"]["window"] == row["after"]["window"]
        assert row["before"]["flags"] and not row["after"]["flags"]

    # Condition on the multiset of pooled scores. Only ranks 69 and 70 tie.
    # Affected orientations have 35 calibrators below the tied pair, exactly
    # one calibrator in it and 3 above. Uniform audit-label positions make the
    # misses uniform given their count under either orientation.
    one_orientation = Fraction(comb(68, 35) * comb(9, 3), comb(79, 39))
    baseline = audit.null_size("product", ALPHA)
    lower_calibrator, upper_calibrator = 7, 6
    lower_size = conditional_product_size(audit, lower_calibrator)
    upper_size = conditional_product_size(audit, upper_calibrator)
    unsafe_closed = baseline + one_orientation * (upper_size - lower_size)

    calibration_ranks = set(range(1, 36)) | {69, 71, 72, 73}
    scores = [69 if i == 70 else i for i in range(1, 80)]
    calibration = [score for i, score in enumerate(scores, 1) if i in calibration_ranks]
    batch = [score for i, score in enumerate(scores, 1) if i not in calibration_ranks]
    envelope = score_closed_batch(audit, calibration, batch)
    assert envelope.tied_audit_count == 1 and sum(envelope.misses) == upper_calibrator
    # The bound on the tied event is constant because it depends on K_closed.
    conservative_closed = baseline + one_orientation * (
        2 * (envelope.p_product_bound <= ALPHA) - lower_size - upper_size
    )
    assert conservative_closed <= ALPHA < unsafe_closed
    return {
        "nonmonotone_product": reversals,
        "closed_endpoint_null": {
            "tied_pooled_ranks": [69, 70], "event_probability_per_orientation": probability(one_orientation),
            "audited_null_size_with_random_ties": probability(baseline),
            "unsafe_strict_labels_with_randomized_null": probability(unsafe_closed),
            "closed_endpoint_product_bound_size": probability(conservative_closed),
            "closed_endpoint_bound_on_split_tie": probability(envelope.p_product_bound),
        },
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="verify without writing")
    args = parser.parse_args()
    path = Path(__file__).with_name("r1_examples.json")
    data = examples()
    payload = json.dumps(data, indent=2) + "\n"
    if args.check:
        if path.read_text(encoding="utf-8") != payload:
            parser.error("review examples have changed")
    else:
        path.write_text(payload, encoding="utf-8")
    endpoint = data["closed_endpoint_null"]
    print("R1 examples: two exact decision reversals. Closed-endpoint null "
          f"size {endpoint['unsafe_strict_labels_with_randomized_null']['value']:.6%} "
          f"using naive labels, {endpoint['closed_endpoint_product_bound_size']['value']:.6%} "
          "using the conservative bound.")


if __name__ == "__main__":
    main()
