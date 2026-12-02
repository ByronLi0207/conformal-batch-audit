"""Regenerate analytic checks, raw-score examples, and the README figure."""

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


def hero(
    examples: dict[str, dict], sizes: dict[str, dict], alpha: Fraction, batch_size: int,
) -> None:
    green, orange, dim = "#96dbbd", "#ffb37f", "#436061"
    lines = [
        '<svg xmlns="http://www.w3.org/2000/svg" width="1120" height="430" '
        'viewBox="0 0 1120 430" role="img" aria-labelledby="title desc">',
        '<title id="title">Same coverage, different failure patterns</title>',
        '<desc id="desc">Two batches with identical coverage. Only the clustered batch '
        'triggers the joint audit. The shared-threshold audit controls false alarms.</desc>',
        '<rect width="1120" height="430" rx="20" fill="#102a2c"/>',
        '<g font-family="system-ui, sans-serif" fill="#edf6ef">',
        '<text x="44" y="63" font-size="33" font-weight="700">Same coverage, '
        'different failure patterns</text>',
        '<text x="44" y="96" font-size="17" fill="#bcceca">A fixed batch shares one '
        'calibration cutoff. An exact audit counts misses and looks for clusters.</text>',
        '<text x="1076" y="132" font-size="13" text-anchor="end" font-weight="650" '
        'letter-spacing="1.2" fill="#bcceca">JOINT P-VALUE</text>',
        '<rect x="38" y="207" width="1044" height="78" rx="10" fill="#193a3c"/>',
    ]
    for key, y in (("dispersed", 158), ("clustered", 234)):
        example = examples[key]
        misses = example["miss_positions"]
        coverage = example["coverage"]
        lines.extend([
            f'<text x="53" y="{y + 9}" font-size="21" font-weight="680">{key.title()} misses</text>',
            f'<text x="53" y="{y + 34}" font-size="15" fill="#bcceca">'
            f'{coverage:.0%} covered · {len(misses)} misses</text>',
        ])
        for i in range(1, batch_size + 1):
            missed = i in misses
            x = 272 + (i - 1) * 16.0
            height, color = (27, orange) if missed else (9, dim)
            lines.append(f'<rect x="{x:g}" y="{y + 10 - height / 2:g}" width="12" '
                         f'height="{height}" rx="2" fill="{color}"/>')
        p = example["p_values"]["product"]["value"]
        color = orange if example["product_alert"] else "#edf6ef"
        p_text = f"{p:.3f}" if p >= 0.001 else f"{p:.2e}".replace("e-0", "e−")
        lines.append(f'<text x="1070" y="{y + 19}" text-anchor="end" font-size="30" '
                     f'font-weight="680" fill="{color}">{p_text}</text>')
    product_size, naive_size = sizes["product"]["value"], sizes["iid"]["value"]
    lines.extend([
        '<line x1="44" x2="1076" y1="316" y2="316" stroke="#436061"/>',
        f'<text x="44" y="354" font-size="22" font-weight="680">False alarms at a '
        f'{float(alpha):.0%} cutoff</text>',
        '<text x="44" y="383" font-size="16" fill="#bcceca">Exact null calculation '
        'for one predeclared exchangeable batch</text>',
        f'<text x="740" y="353" text-anchor="end" font-size="27" fill="{green}" '
        f'font-weight="700">{product_size:.2%}</text>',
        '<text x="740" y="383" text-anchor="end" font-size="16" fill="#bcceca">Joint audit</text>',
        f'<text x="1068" y="353" text-anchor="end" font-size="27" fill="{orange}" '
        f'font-weight="700">{naive_size:.2%}</text>',
        '<text x="1068" y="383" text-anchor="end" font-size="16" fill="#bcceca">Naive binomial</text>',
        '</g></svg>',
    ])
    (HERE / "hero.svg").write_text("\n".join(lines) + "\n", encoding="utf-8")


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
    hero(examples, sizes, alpha, m)
    print(f"Analytic verification: {checks['beta_binomial_masses']} mixture masses, "
          f"{checks['independent_p_value_checks']} enumerated p-values, "
          "and the closed-form clustered scan agree exactly.")


if __name__ == "__main__":
    main()
