"""Regenerate analytic checks and the raw-score examples."""

from collections import Counter
import csv
from fractions import Fraction
from itertools import combinations, product
import json
from math import comb, prod
from pathlib import Path

from conformal_batch_audit import AuditPlan, ExactAudit
from conformal_batch_audit.cli import score_report

HERE = Path(__file__).resolve().parent
EXAMPLES = HERE.parent / "examples"
POSITIONS = {"dispersed": (3, 10, 17, 24, 31, 38),
             "clustered": (14, 15, 16, 17, 18, 19)}
METHODS = ("count", "scan", "product", "min", "iid")


def write_json(path: Path, value: object) -> None:
    path.write_text(json.dumps(value, indent=2, allow_nan=False) + "\n", encoding="utf-8")


def rising(value: int, length: int) -> int:
    return prod(range(value, value + length))


def beta_mixture(audit: ExactAudit) -> int:
    n, q, m = audit.plan.n_calibration, audit.plan.rank, audit.plan.batch_size
    a, b = n + 1 - q, q
    for k, mass in enumerate(audit.count_mass):
        denominator = rising(a + b, m)
        numerator = comb(m, k) * rising(a, k) * rising(b, m - k)
        assert mass == Fraction(numerator, denominator)
    return m + 1


def short_oracle() -> dict[str, int]:
    plan = AuditPlan(4, 3, 6, (2, 4))
    audit = ExactAudit(plan)
    n, q, m = plan.n_calibration, plan.rank, plan.batch_size
    allocations = list(combinations(range(n + m), n))
    totals = Counter(m + q - 1 - chosen[q - 1] for chosen in allocations)
    masks = list(product((0, 1), repeat=m))
    weights = {row: Fraction(totals[sum(row)], len(allocations) * comb(m, sum(row)))
               for row in masks}
    scan_raw = {}
    for row in masks:
        k = sum(row)
        uniform = [other for other in masks if sum(other) == k]
        scan_raw[row] = min(
            Fraction(sum(sum(other[:w]) >= sum(row[start:start + w]) for other in uniform),
                     len(uniform))
            for w in plan.windows for start in range(m - w + 1)
        )
    quantities = {}
    for row in masks:
        count = sum(weight for other, weight in weights.items() if sum(other) >= sum(row))
        scan = Fraction(sum(sum(other) == sum(row) and scan_raw[other] <= scan_raw[row]
                            for other in masks), comb(m, sum(row)))
        quantities[row] = (count, scan, count * scan, min(count, scan))
    for row in masks:
        count, scan, product_value, min_value = quantities[row]
        joint_product = sum(weight for other, weight in weights.items()
                            if quantities[other][2] <= product_value)
        joint_min = sum(weight for other, weight in weights.items()
                        if quantities[other][3] <= min_value)
        actual = audit.evaluate(row)
        assert (actual.p_count, actual.p_scan, actual.p_product, actual.p_min) == (
            count, scan, joint_product, joint_min,
        )
    return {"pooled_rank_allocations": len(allocations), "binary_words": len(masks),
            "independent_p_value_checks": 4 * len(masks)}


def local_reference(audit: ExactAudit) -> int:
    m = audit.plan.batch_size
    count = 0
    with (HERE / "reference_cells.csv").open("w", newline="", encoding="utf-8") as file:
        writer = csv.writer(file, lineterminator="\n")
        writer.writerow(("kind", "n", "rank", "m", "k", "width", "x", "probability"))
        for k in range(m + 1):
            args = (audit.plan.n_calibration, audit.plan.rank, m, k)
            writer.writerow(("count-mass", *args, "", "", float(audit.count_mass[k])))
            writer.writerow(("iid-upper", *args, "", "", float(audit.iid_tails[k])))
            for w in audit.plan.windows:
                for x, value in enumerate(audit.local_tails[k][w]):
                    writer.writerow(("local-upper", *args, w, x, float(value)))
                    count += 1
    return count


def write_scores(path: Path, values: list[float]) -> None:
    with path.open("w", newline="", encoding="utf-8") as file:
        writer = csv.writer(file, lineterminator="\n")
        writer.writerow(("score",))
        writer.writerows((f"{value:.4f}",) for value in values)


def main() -> None:
    design = json.loads((HERE / "design.json").read_text(encoding="utf-8"))["plan"]
    alpha = Fraction(design["alpha"])
    plan = AuditPlan(design["n_calibration"], design["rank"], design["batch_size"],
                     tuple(design["windows"]))
    audit = ExactAudit(plan)
    scores = [i / 40 for i in range(1, plan.n_calibration + 1)]
    write_scores(EXAMPLES / "calibration.csv", scores)
    write_json(EXAMPLES / "plan.json", {**design, "tie_seed": None})
    examples = {}
    for key, misses in POSITIONS.items():
        batch = [0.98 + i / 1000 if i in misses else 0.21 + i / 1000
                 for i in range(1, plan.batch_size + 1)]
        write_scores(EXAMPLES / f"{key}.csv", batch)
        examples[key] = score_report(plan, alpha, None, scores, batch)

    # Six misses fit a seven-position window exactly when their span is five
    # (all consecutive) or six (one gap at one of five interior positions).
    m, k = plan.batch_size, 6
    span_count = m - 5 + (m - 6) * comb(5, 4)
    span_p = Fraction(span_count, comb(m, k))
    assert str(span_p) == examples["clustered"]["p_values"]["scan"]["exact"]
    assert examples["dispersed"]["p_values"]["count"] == examples["clustered"]["p_values"]["count"]

    checks = {
        "beta_binomial_masses": beta_mixture(audit),
        **short_oracle(),
        "local_hypergeometric_cells": local_reference(audit),
        "clustered_closed_form_words": span_count,
        "clustered_closed_form_scan": str(span_p),
    }
    sizes = {}
    for name in METHODS:
        size = audit.null_size(name, alpha)
        sizes[name] = {"exact": str(size), "value": float(size)}
    output = {"design": design, "checks": checks, "examples": examples,
              "nonrandomized_null_sizes": sizes}
    write_json(HERE / "exact.json", output)
    print(f"Analytic verification: {checks['beta_binomial_masses']} mixture masses, "
          f"{checks['independent_p_value_checks']} enumerated p-values, "
          "and the closed-form clustered scan agree exactly.")


if __name__ == "__main__":
    main()
