"""Run one score audit against a saved design."""

import argparse
import csv
from fractions import Fraction
import json
import math
from pathlib import Path
from typing import Optional, Sequence

from . import AuditPlan, ExactAudit, score_batch


def parse_alpha(value: str) -> Fraction:
    if not isinstance(value, str):
        raise ValueError("alpha must be a decimal or rational string")
    try:
        alpha = Fraction(value)
    except (ValueError, ZeroDivisionError) as error:
        raise ValueError("alpha must be a decimal or rational string") from error
    if not 0 < alpha < 1:
        raise ValueError("alpha must be strictly between zero and one")
    return alpha


def read_scores(path: Path) -> list[float]:
    with path.open(encoding="utf-8-sig", newline="") as file:
        reader = csv.DictReader(file, strict=True)
        if not reader.fieldnames or reader.fieldnames.count("score") != 1:
            raise ValueError(f"{path}: expected exactly one column named score")
        if len(set(reader.fieldnames)) != len(reader.fieldnames):
            raise ValueError(f"{path}: duplicate CSV headers")
        scores = []
        for row in reader:
            if None in row or None in row.values():
                raise ValueError(f"{path}: row {reader.line_num} has the wrong number of fields")
            try:
                score = float(row["score"])
            except ValueError as error:
                raise ValueError(f"{path}: row {reader.line_num} must have a finite score") from error
            if not math.isfinite(score):
                raise ValueError(f"{path}: row {reader.line_num} must have a finite score")
            scores.append(score)
        return scores


def read_plan(path: Path) -> tuple[AuditPlan, Fraction, Optional[int]]:
    data = json.loads(path.read_text(encoding="utf-8-sig"))
    required = {"n_calibration", "rank", "batch_size", "windows", "alpha"}
    if not isinstance(data, dict) or not required <= data.keys() <= required | {"tie_seed"}:
        raise ValueError("plan must contain n_calibration, rank, batch_size, windows and alpha. "
                         "tie_seed is optional")
    if not isinstance(data["windows"], list):
        raise ValueError("plan windows must be an array of integers")
    for key in ("n_calibration", "rank", "batch_size"):
        if type(data[key]) is not int:
            raise ValueError(f"plan {key} must be an integer")
    tie_seed = data.get("tie_seed")
    if tie_seed is not None and (type(tie_seed) is not int or tie_seed < 0):
        raise ValueError("tie_seed must be a nonnegative integer or null")
    plan = AuditPlan(data["n_calibration"], data["rank"], data["batch_size"],
                     tuple(data["windows"]))
    return plan, parse_alpha(data["alpha"]), tie_seed


def plan_payload(plan: AuditPlan, alpha: Fraction, tie_seed: Optional[int]) -> dict:
    return {
        "n_calibration": plan.n_calibration, "rank": plan.rank,
        "batch_size": plan.batch_size, "windows": list(plan.windows),
        "alpha": str(alpha), "tie_seed": tie_seed,
    }


def score_report(
    plan: AuditPlan, alpha: Fraction, tie_seed: Optional[int],
    calibration: Sequence[float], batch: Sequence[float],
) -> dict:
    if len(calibration) != plan.n_calibration:
        raise ValueError(f"calibration size {len(calibration)} does not match plan "
                         f"({plan.n_calibration})")
    if len(batch) != plan.batch_size:
        raise ValueError(f"batch size {len(batch)} does not match plan ({plan.batch_size})")
    scored = score_batch(calibration, batch, plan.rank, tie_seed=tie_seed)
    audit = ExactAudit(plan)
    stat = audit.evaluate(scored.misses)
    p_values = {
        "count": stat.p_count, "scan": stat.p_scan, "product": stat.p_product,
        "min": stat.p_min, "iid": stat.p_iid,
    }
    return {
        "plan": plan_payload(plan, alpha, tie_seed), "threshold": scored.threshold,
        "tie_seed_used": scored.tie_seed, "miss_count": stat.miss_count,
        "miss_positions": [i for i, miss in enumerate(scored.misses, 1) if miss],
        "coverage": (plan.batch_size - stat.miss_count) / plan.batch_size,
        "strongest_window": stat.window,
        "p_values": {method: {"exact": str(value), "value": float(value)}
                     for method, value in p_values.items()},
        "product_alert": stat.p_product <= alpha,
        "exact_product_size": str(audit.null_size("product", alpha)),
    }


def print_report(report: dict) -> None:
    plan = report["plan"]
    print(f"Batch: {report['miss_count']}/{plan['batch_size']} missed "
          f"({report['coverage']:.1%} covered). Cutoff score {report['threshold']:g}.")
    verdict = "ALERT" if report["product_alert"] else "No alert"
    print(f"{verdict} at alpha={plan['alpha']} (exact product rule).")
    for method, result in report["p_values"].items():
        label = "iid (comparison only)" if method == "iid" else method
        print(f"  {label:<22} p = {result['value']:.8g}")
    start, end, misses = report["strongest_window"]
    print(f"Strongest descriptive window: rows {start}–{end}, {misses} misses.")
    if report["tie_seed_used"] is not None:
        print(f"Tie replay code: {report['tie_seed_used']}")
    print("Scope: one predeclared batch under joint score exchangeability.")


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(prog="conformal-batch-audit", description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    design = sub.add_parser("plan", help="write a frozen audit design to standard output")
    design.add_argument("--n-calibration", type=int, required=True)
    design.add_argument("--rank", type=int, required=True)
    design.add_argument("--batch-size", type=int, required=True)
    design.add_argument("--windows", required=True, help="comma-separated window lengths")
    design.add_argument("--alpha", default="0.05")
    design.add_argument("--tie-seed", type=int, help="optional permutation code for tie replay")
    audit = sub.add_parser("audit", help="evaluate ordered score rows under a saved plan")
    audit.add_argument("--plan", type=Path, required=True)
    audit.add_argument("--calibration", type=Path, required=True)
    audit.add_argument("--batch", type=Path, required=True)
    audit.add_argument("--json", action="store_true", help="emit machine-readable exact tails")
    args = parser.parse_args(argv)

    try:
        if args.command == "plan":
            try:
                windows = tuple(int(width) for width in args.windows.split(","))
            except ValueError as error:
                raise ValueError("windows must be comma-separated integers") from error
            if args.tie_seed is not None and args.tie_seed < 0:
                raise ValueError("tie_seed must be nonnegative")
            plan = AuditPlan(args.n_calibration, args.rank, args.batch_size, windows)
            print(json.dumps(plan_payload(plan, parse_alpha(args.alpha), args.tie_seed), indent=2))
            return 0

        plan, alpha, tie_seed = read_plan(args.plan)
        report = score_report(
            plan, alpha, tie_seed, read_scores(args.calibration), read_scores(args.batch),
        )
        if args.json:
            print(json.dumps(report, indent=2, allow_nan=False))
        else:
            print_report(report)
        return 0
    except (ValueError, TypeError, OSError, csv.Error) as error:
        parser.error(str(error))
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
