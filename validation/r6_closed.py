"""Reproduce reviewed floating-point endpoint and tied-completion cases."""

import argparse
from datetime import date
from fractions import Fraction
from itertools import product
import json
from pathlib import Path

from conformal_batch_audit import AuditPlan, ExactAudit, score_closed_batch
from conformal_batch_audit.closed import _closed_fusion_bounds
from validation.r1_examples import probability
from validation.weather import AuditDay


def compare_tie_bounds() -> dict:
    audit = ExactAudit(AuditPlan(39, 36, 40, (4, 7)))
    calibration = [0] * 39
    cases = []
    for tie_count in (12, 13):
        tied = tuple(range(12, 12 + 2 * tie_count, 2))
        scores = [1] * 4 + [-1] * 36
        for i in tied:
            scores[i] = 0
        result = score_closed_batch(audit, calibration, scores)
        literal = list(result.misses)
        brute_max = {"product": Fraction(0), "min": Fraction(0)}
        for bits in product((0, 1), repeat=tie_count):
            for i, value in zip(tied, bits):
                literal[i] = value
            completion = audit.evaluate(literal)
            brute_max["product"] = max(brute_max["product"], completion.p_product)
            brute_max["min"] = max(brute_max["min"], completion.p_min)
        calculated = _closed_fusion_bounds(audit, result.misses, tied, methods=("product", "min"))
        assert calculated == brute_max
        assert result.p_product_bound == calculated["product"]
        old_envelope = max(p for score, p in audit.joint_tails["product"].items()
                           if score <= result.p_count)
        cases.append({
            "tie_positions_one_based": [i + 1 for i in tied],
            "explicit_completions_checked": 2 ** tie_count,
            "old_product_bound": probability(brute_max["product"] if tie_count == 12 else old_envelope),
            "new_product_bound": probability(calculated["product"]),
            "new_minimum_bound": probability(calculated["min"]),
        })
    return {"design": {"n_calibration": 39, "rank": 36, "batch_size": 40, "windows": [4, 7]},
            "strict_miss_positions_one_based": [1, 2, 3, 4], "cases": cases}


def compare_weather_endpoints() -> list[dict]:
    audit = ExactAudit(AuditPlan(4, 4, 5, (2,)))
    cases = []
    for observed, forecast in ((-8.0, 0.2), (-5.0, 3.2)):
        row = AuditDay(date(2024, 1, 1), observed, forecast, 8.2, "")
        old = int(observed < row.lower or observed > row.upper)
        strict = (row.miss,) * audit.plan.batch_size
        tied = tuple(range(audit.plan.batch_size)) if row.score == row.cutoff else ()
        bound = _closed_fusion_bounds(audit, strict, tied, methods=("product",))
        assert old == 1 and row.miss == 0 and len(tied) == 5
        cases.append({
            "observed": observed, "forecast": forecast, "cutoff": row.cutoff,
            "floating_point_lower_coordinate": row.lower, "score": row.score,
            "old_miss_count": old * audit.plan.batch_size, "new_miss_count": sum(strict),
            "new_tie_count": len(tied),
            "old_product_p_value": probability(audit.evaluate((old,) * audit.plan.batch_size).p_product),
            "new_product_bound": probability(bound["product"]),
        })
    return cases


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="verify without writing")
    args = parser.parse_args()
    evidence = {"reviewed_tie_counts": compare_tie_bounds(), "weather_endpoints": compare_weather_endpoints()}
    text = json.dumps(evidence, indent=2) + "\n"
    path = Path(__file__).with_name("r6_closed.json")
    if args.check:
        if path.read_text(encoding="utf-8") != text:
            parser.error("R6 closed-endpoint evidence differs from its checked-in output")
    else:
        path.write_text(text, encoding="utf-8")
    last = evidence["reviewed_tie_counts"]["cases"][-1]
    print(f"R6 closed endpoints: at 13 ties, product bound {last['new_product_bound']['value']:.6%}"
          f" instead of {last['old_product_bound']['value']:.6%}; both floating-point cases cover all five rows.")


if __name__ == "__main__":
    main()
