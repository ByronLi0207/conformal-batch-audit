"""Match a classical lower-tail binary runs test to the shared-cutoff null."""

import argparse
from fractions import Fraction
from itertools import product
import json
from math import comb
from pathlib import Path

from conformal_batch_audit import AuditPlan, ExactAudit

from .r2_study import ZERO, attained_size, matched_boundary, percent, rejection_chance, table_row
from .r3_power import describe_plan, mix_tails, shift_word_mass, translated_indices


HERE = Path(__file__).resolve().parent


def run_count(word: tuple[int, ...]) -> int:
    return 1 + sum(left != right for left, right in zip(word, word[1:]))


def _compositions(total: int, blocks: int) -> int:
    """Count allocations of total equal bits to ordered, nonempty runs."""
    if blocks == 0:
        return int(total == 0)
    return comb(total - 1, blocks - 1) if blocks <= total else 0


def conditional_run_tails(m: int, k: int) -> tuple[Fraction, ...]:
    """Return P(R <= r | K=k) for each total number of binary runs r."""
    words = comb(m, k)
    zeros = m - k
    cumulative = 0
    tails = [ZERO]
    for runs in range(1, m + 1):
        half = runs // 2
        if runs % 2:
            # One extra run of the first symbol, for either starting bit.
            at_runs = (_compositions(k, half + 1) * _compositions(zeros, half)
                       + _compositions(k, half) * _compositions(zeros, half + 1))
        else:
            at_runs = 2 * _compositions(k, half) * _compositions(zeros, half)
        cumulative += at_runs
        tails.append(Fraction(cumulative, words))
    assert cumulative == words
    return tuple(tails)


def exact_runs_comparison(audit: ExactAudit, design: dict, alpha: Fraction) -> dict:
    m = audit.plan.batch_size
    tails = tuple(conditional_run_tails(m, k) for k in range(m + 1))
    pool = mix_tails(audit.count_mass, (tuple(p for p in row if p) for row in tails))
    runs_boundary = matched_boundary(pool, alpha)
    product_boundary = audit.boundary("product", alpha)
    assert attained_size(pool.items(), runs_boundary) == alpha

    regions = {layout["id"]: translated_indices(m, layout["widths"], layout["gap"])
               for layout in design["nonlinear_shift_layouts"]}
    shifted, = {len(positions[0]) for positions in regions.values()}
    word_masses = {
        (a, b): shift_word_mass(audit.plan, shifted, a, b, design["shift_root_degree"])
        for a in range(shifted + 1) for b in range(m - shifted + 1)
    }
    null_masses = tuple(mass / comb(m, k) for k, mass in enumerate(audit.count_mass))
    power = {name: dict.fromkeys(("product", "runs"), ZERO) for name in ("null", *regions)}
    mass_totals = dict.fromkeys(power, ZERO)
    for word in product((0, 1), repeat=m):
        k = sum(word)
        p_product = audit.evaluate(word).p_product
        p_runs = tails[k][run_count(word)]
        product_chance = rejection_chance(p_product, product_boundary)
        runs_chance = rejection_chance(p_runs, runs_boundary)
        masses = {"null": null_masses[k]}
        for name, placements in regions.items():
            counts = (sum(word[i] for i in placement) for placement in placements)
            masses[name] = sum((word_masses[a, k - a] for a in counts), ZERO) / len(placements)
        for name, mass in masses.items():
            mass_totals[name] += mass
            power[name]["product"] += mass * product_chance
            power[name]["runs"] += mass * runs_chance
    assert set(mass_totals.values()) == {1}
    assert set(power["null"].values()) == {alpha}
    return {
        "target_marginal_size": alpha,
        "words_enumerated": 2 ** m,
        "runs_boundary_conditional_p": runs_boundary[0],
        "runs_reject_at_boundary": runs_boundary[1],
        "product_boundary_p": product_boundary[0],
        "product_reject_at_boundary": product_boundary[1],
        "power": power,
    }


def render_report(plan: AuditPlan, design: dict, evidence: dict) -> str:
    alpha = percent(evidence["target_marginal_size"], 0)
    labels = {"null": "Null", **{row["id"]: row["label"] for row in design["nonlinear_shift_layouts"]}}
    table = "\n".join((
        table_row("Layout", ["Product", "Total runs, lower tail"]),
        table_row("---", ["---:", "---:"]),
        *(table_row(labels[name], [percent(row["product"]), percent(row["runs"])])
          for name, row in evidence["power"].items()),
    ))
    cutoff, gamma = evidence["runs_boundary_conditional_p"], evidence["runs_reject_at_boundary"]
    return f"""# Exact comparison with the total-runs diagnostic

The Wald–Wolfowitz statistic counts consecutive runs of like symbols. For an audit word it counts both runs of misses and runs of covered predictions. The lower tail targets fewer runs than expected under uniform placement at the same miss total. Its interpretation concerns overall alternation across the batch. [Wald and Wolfowitz, 1940](https://doi.org/10.1214/aoms/1177731909)

At a fixed miss total, count words by alternating the two kinds of runs. For a given starting bit and total run count, the number of runs of each bit is fixed. Count the positive compositions of the miss total and coverage total into their respective numbers of runs. Add the counts for both starting bits, and divide by the binomial word count to obtain the exact conditional distribution.

Pool the conditional lower-tail p-value masses over the shared-cutoff beta-binomial count law. A single marginal boundary rejects below the conditional fraction `{cutoff}` and at equality with probability `{gamma}` ({percent(gamma)}). Both methods in the table attain exactly {alpha} under the same null using randomized boundaries.

The plan uses {describe_plan(plan)}. The calculation sums exact probabilities over all {evidence['words_enumerated']:,} words for the same translated degree-{design['shift_root_degree']} score shifts as the R3 study.

{table}

The two methods weight placement evidence differently. Total runs measures alternation, while the product incorporates the count of misses and the most concentrated planned window. The alternatives are synthetic and their rejection probabilities describe the declared score models.

[Exact evidence](r4_runs.json) · [Shared score-shift design and derivation](r3_power.md)

Run `uv run --locked python -B -m validation.r4_runs` to regenerate, or append `--check` for a read-only comparison.
"""


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="compare artifacts without writing")
    args = parser.parse_args()
    design = json.loads((HERE / "r3_power_design.json").read_text(encoding="utf-8"))
    plan = AuditPlan(**design["nonlinear_shift_plan"])
    evidence = exact_runs_comparison(ExactAudit(plan), design, Fraction(design["alpha"]))
    outputs = {
        "r4_runs.json": json.dumps(evidence, default=str, indent=2) + "\n",
        "r4_runs.md": render_report(plan, design, evidence),
    }
    for filename, contents in outputs.items():
        path = HERE / filename
        if args.check:
            if not path.is_file() or path.read_bytes() != contents.encode("utf-8"):
                parser.exit(1, f"stale study output {filename}\n")
        else:
            path.write_text(contents, encoding="utf-8")
    print("R4 total-runs artifacts match." if args.check else "Wrote R4 total-runs artifacts.")


if __name__ == "__main__":
    main()
