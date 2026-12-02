"""Reproduce the clustered audit with one covered cutoff tie."""

import argparse
import json
from pathlib import Path

from conformal_batch_audit import ExactAudit
from conformal_batch_audit.cli import read_plan, read_scores, score_report


HERE = Path(__file__).resolve().parent
EXAMPLES = HERE.parent / "examples"
TIED_POSITION = 20


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="verify without writing")
    args = parser.parse_args()
    plan, alpha, tie_seed = read_plan(EXAMPLES / "plan.json")
    calibration = read_scores(EXAMPLES / "calibration.csv")
    batch = read_scores(EXAMPLES / "clustered.csv")
    batch[TIED_POSITION - 1] = sorted(calibration)[plan.rank - 1]
    report = score_report(plan, alpha, tie_seed, calibration, batch, closed=True)

    audit = ExactAudit(plan)
    covered = [int(i in report["miss_positions"]) for i in range(1, plan.batch_size + 1)]
    missed = covered.copy()
    missed[TIED_POSITION - 1] = 1
    p_covered, p_missed = (audit.evaluate(bits).p_product for bits in (covered, missed))
    bound = report["p_values"]["product_bound"]
    assert bound["exact"] == str(max(p_covered, p_missed))
    assert report["product_alert"] and max(p_covered, p_missed) <= alpha
    count_tail = audit.count_tails[sum(covered)]
    envelope = max(p for score, p in audit.joint_tails["product"].items() if score <= count_tail)

    evidence = {
        "tied_position": TIED_POSITION,
        "literal_miss_positions": report["miss_positions"],
        "alpha": str(alpha),
        "product_if_tie_covered": str(p_covered),
        "product_if_tie_missed": str(p_missed),
        "product_upper_bound": bound,
        "original_count_envelope": {"exact": str(envelope), "value": float(envelope)},
        "calibration_method": report["calibration_method"],
        "product_alert": report["product_alert"],
    }
    path = HERE / "r2_closed.json"
    payload = json.dumps(evidence, indent=2) + "\n"
    if args.check:
        if path.read_text(encoding="utf-8") != payload:
            parser.error("closed-endpoint example has changed")
    else:
        path.write_text(payload, encoding="utf-8")
    print(f"R2 closed endpoints: bound {bound['value']:.8g}, count envelope {float(envelope):.8g}.")


if __name__ == "__main__":
    main()
