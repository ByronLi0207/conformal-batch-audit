"""Compare marginal run matching and an exact nonlinear-shift likelihood rule."""

import argparse
from collections import defaultdict
from fractions import Fraction
from itertools import product
import json
from math import comb
from pathlib import Path
from typing import Iterable, Mapping, Sequence

from conformal_batch_audit import AuditPlan, ExactAudit

from .r2_study import (
    METHODS as R2_METHODS,
    ZERO,
    MatchedRules,
    attained_size,
    bit_word,
    gap_chain_length,
    matched_boundary,
    percent,
    pvalue_mass,
    rejection_chance,
    table_row,
)


HERE = Path(__file__).resolve().parent
RUN_METHODS = {"longest_run": 0, "gap_chain": 1}
METHOD_LABELS = {
    "product": "Product",
    "count": "Count",
    "scan_marginal": "Scan, marginal",
    "longest_run": "Run, conditional",
    "longest_run_marginal": "Run, marginal",
    "gap_chain": "Chain, conditional",
    "gap_chain_marginal": "Chain, marginal",
    "likelihood": "Likelihood",
}
COMPARATORS = tuple(method for method in METHOD_LABELS if method != "likelihood")


def mix_tails(
    count_mass: Sequence[Fraction], rows: Iterable[Sequence[Fraction]],
) -> dict[Fraction, Fraction]:
    """Pool each conditional statistic's discrete p-value masses over the null count."""
    masses = defaultdict(Fraction)
    for count_probability, row in zip(count_mass, rows):
        for p, conditional_probability in pvalue_mass(row):
            masses[p] += count_probability * conditional_probability
    return dict(masses)


class PlacementRules:
    def __init__(self, audit: ExactAudit, alpha: Fraction):
        self.original = MatchedRules(audit, alpha)
        self.boundaries = {}
        self.null_sizes_by_count = {}
        for run, rows in self.original.cluster_rows.items():
            masses = mix_tails(audit.count_mass, rows)
            boundary = self.boundaries[run] = matched_boundary(masses, alpha)
            self.null_sizes_by_count[run] = tuple(
                attained_size(pvalue_mass(row), boundary) for row in rows
            )
            assert attained_size(masses.items(), boundary) == alpha

    def chances(self, word: tuple[int, ...]) -> dict[str, Fraction]:
        _, original = self.original.chances(word)
        chances = dict(zip(R2_METHODS, original))
        positions = tuple(i for i, miss in enumerate(word) if miss)
        for run, gap in RUN_METHODS.items():
            length = gap_chain_length(positions, gap)
            p = self.original.cluster_rows[run][len(positions)][length]
            chances[f"{run}_marginal"] = rejection_chance(p, self.boundaries[run])
        return {key: chances[key] for key in COMPARATORS}


def exact_count_power(
    audit: ExactAudit, alpha: Fraction, patterns: Iterable[Mapping],
) -> dict:
    """Integrate rejection over a null count placed into a prescribed pattern."""
    rules = PlacementRules(audit, alpha)
    m = audit.plan.batch_size
    power = {}
    for config in patterns:
        averages = dict.fromkeys(COMPARATORS, ZERO)
        for k, null_weight in enumerate(audit.count_mass):
            runs = min(k, config["runs"])
            widths = ()
            if runs:
                width, remainder = divmod(k, runs)
                widths = tuple(width + int(i < remainder) for i in range(runs))
            gap = min(config["gap"], (m - k) // (runs - 1)) if runs > 1 else 0
            word = bit_word([1] * k, [0] * (m - k), widths, gap, 0)
            for method, chance in rules.chances(word).items():
                averages[method] += null_weight * chance
        assert averages["count"] == alpha
        power[config["id"]] = averages
    return {
        "power": power,
        "marginal_run_boundaries": {
            method: {"raw_conditional_p_cutoff": cutoff, "reject_at_boundary": gamma}
            for method, (cutoff, gamma) in rules.boundaries.items()
        },
        "marginal_null_size_by_count": rules.null_sizes_by_count,
    }


def reciprocal_beta(a: int, b: int) -> int:
    """Reciprocal of the beta integral for positive integer parameters."""
    return (a + b - 1) * comb(a + b - 2, a - 1)


def shift_word_mass(
    plan: AuditPlan, shifted: int, shifted_misses: int, background_misses: int, degree: int,
) -> Fraction:
    """Mass of one word at a fixed layout when shifted scores are roots of uniforms."""
    q = plan.rank
    b = plan.n_calibration + 1 - q
    background = plan.batch_size - shifted
    a = q + degree * (shifted - shifted_misses) + background - background_misses
    denominator_beta = reciprocal_beta(q, b)
    return sum((
        Fraction((-1) ** j * comb(shifted_misses, j) * denominator_beta,
                 reciprocal_beta(a + degree * j, b + background_misses))
        for j in range(shifted_misses + 1)
    ), ZERO)


def translated_indices(
    size: int, widths: Sequence[int], gap: int,
) -> tuple[tuple[int, ...], ...]:
    base = []
    left = 0
    for width in widths:
        base.extend(range(left, left + width))
        left += width + gap
    return tuple(tuple(i + start for i in base) for start in range(size - base[-1]))


def exact_shift_power(
    audit: ExactAudit, alpha: Fraction, degree: int,
    layouts: Mapping[str, tuple[Sequence[int], int]],
    *, likelihood_reference: str,
) -> dict:
    """Exhaust short words under the null and each nonlinear shift alternative."""
    m = audit.plan.batch_size
    rules = PlacementRules(audit, alpha)
    regions = {name: translated_indices(m, widths, gap) for name, (widths, gap) in layouts.items()}
    shifted_sizes = {len(placements[0]) for placements in regions.values()}
    if len(shifted_sizes) != 1:
        raise ValueError("layouts must shift the same number of scores")
    shifted, = shifted_sizes
    table = {
        (a, b): shift_word_mass(audit.plan, shifted, a, b, degree)
        for a in range(shifted + 1) for b in range(m - shifted + 1)
    }
    null_words = tuple(b / comb(m, k) for k, b in enumerate(audit.count_mass))
    scenarios = ("null", *regions)
    power = {case: dict.fromkeys(COMPARATORS, ZERO) for case in scenarios}
    score_masses = {case: defaultdict(Fraction) for case in scenarios}
    for word in product((0, 1), repeat=m):
        k = sum(word)
        masses = {"null": null_words[k]}
        for case, placements in regions.items():
            counts = [sum(word[i] for i in placement) for placement in placements]
            masses[case] = sum((table[a, k - a] for a in counts), ZERO) / len(placements)
        # Reverse the likelihood ordering so the existing lower-tail boundary
        # calibration applies directly.
        score = -masses[likelihood_reference] / masses["null"]
        chances = rules.chances(word)
        for case, mass in masses.items():
            score_masses[case][score] += mass
            for method, chance in chances.items():
                if chance:
                    power[case][method] += mass * chance

    boundary = matched_boundary(score_masses["null"], alpha)
    for case, masses in score_masses.items():
        assert sum(masses.values()) == 1
        power[case]["likelihood"] = attained_size(masses.items(), boundary)
    assert set(power["null"].values()) == {alpha}
    assert power[likelihood_reference]["likelihood"] == max(power[likelihood_reference].values())
    assert len({power[case]["count"] for case in layouts}) == 1
    return {
        "words_enumerated": 2 ** m,
        "shifted_scores_per_layout": shifted,
        "likelihood_reference": likelihood_reference,
        "likelihood_boundary": {"ratio": -boundary[0], "reject_at_boundary": boundary[1]},
        "power": power,
    }


def format_table(rows: Mapping[str, Mapping[str, Fraction]], labels: Mapping[str, str]) -> str:
    methods = tuple(next(iter(rows.values())))
    return "\n".join((
        table_row("Layout", [METHOD_LABELS[key] for key in methods]),
        table_row("---", ["---:"] * len(methods)),
        *(table_row(labels[case], [percent(row[method]) for method in methods])
          for case, row in rows.items()),
    ))


def describe_plan(plan: AuditPlan) -> str:
    window_list = ", ".join(map(str, plan.windows))
    return (f"{plan.n_calibration} calibration scores, rank {plan.rank}, "
            f"a batch of {plan.batch_size}, and windows of {window_list}")


def render_report(design: dict, count: dict, shift: dict, plans: Sequence[AuditPlan]) -> str:
    alpha = percent(Fraction(design["alpha"]), 0)
    count_labels = {row["id"]: row["label"] for row in design["count_preserving_patterns"]}
    shift_labels = {"null": "Null", **{row["id"]: row["label"] for row in design["nonlinear_shift_layouts"]}}
    reference = shift["likelihood_reference"]
    cut, gamma = shift["likelihood_boundary"].values()
    conditional_maxima = [
        max(enumerate(count["marginal_null_size_by_count"][method]), key=lambda row: row[1])
        for method in RUN_METHODS
    ]
    interruption = count["power"]["interrupted"]
    separated = shift["power"]["separated"]
    return f"""# Run calibration and a likelihood reference

## Matching runs at the same marginal size

The reference plan uses {describe_plan(plans[0])}. Both the longest run and the chain allowing one covered position between misses use their exact conditional tail given the miss total. To obtain a single marginal boundary, pool each conditional tail's probability masses against the beta-binomial law of that total. Randomize on the boundary to attain exactly {alpha}. The alternative conditional policy spends {alpha} separately at every total. The marginal policies reach conditional size {percent(conditional_maxima[0][1])} at K={conditional_maxima[0][0]} for the run and {percent(conditional_maxima[1][1])} at K={conditional_maxima[1][0]} for the chain.

The following exact powers hold the miss-count distribution fixed at the null. Misses are placed in the declared runs, with an extra miss in the first run for odd totals. Shorten the prescribed gap when the batch cannot fit it. Translating a layout within the batch preserves these statistics. All columns spend the same {alpha} marginal size.

{format_table(count["power"], count_labels)}

For the interrupted layout, pooled marginal calibration raises the longest-run power from {percent(interruption["longest_run"])} to {percent(interruption["longest_run_marginal"])}. The gap-tolerant chain keeps its advantage over the longest run under either allocation.

## Exact power with nonlinear score shifts

The second plan uses {describe_plan(plans[1])}. Calibration and background scores are independent Uniform(0,1). Every shifted layout replaces {shift["shifted_scores_per_layout"]} independent uniforms by their degree-{design["shift_root_degree"]} roots and starts uniformly among its admissible translations. The miss probability at a shifted position conditional on cutoff t is 1−t^d, with d the root degree. It is 1−t at a background position. Conditional on t the bits are independent.

If s positions are shifted and a shifted and b background positions miss, the word likelihood at that translation is

```text
(1 − t^d)^a t^[d(s − a)] (1 − t)^b t^[m − s − b].
```

Expand (1−t^d)^a and integrate each term against the Beta(q,n+1−q) cutoff density. Average the exact rational masses over the possible translations. The likelihood benchmark orders words by their likelihood under the **{shift_labels[reference].lower()}** alternative divided by their null likelihood. Of the {shift["words_enumerated"]:,} possible words, the rule rejects those with ratio above {float(cut):.6g}, and rejects at that boundary with probability {percent(gamma, 4)}. The exact ratio and probability are in the machine-readable results.

{format_table(shift["power"], shift_labels)}

The Neyman–Pearson likelihood rule is tailored to the declared contiguous-shift law. Its ranking is evaluated unchanged on the other layouts. For the widely separated blocks, its power is {percent(separated["likelihood"])} and the count rule's power is {percent(separated["count"])}. The count rule has the same power for each shifted layout because the number of scores drawn from each distribution is held fixed. The score deformation and block layouts are synthetic. Prospective detection and intervention value require new observations under a frozen plan.

[Study design](r3_power_design.json) · [Exact null rates, boundaries and powers](r3_power.json)

Run `uv run --locked python -B -m validation.r3_power` to regenerate, or append `--check` for a read-only comparison.
"""


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="compare artifacts without writing")
    args = parser.parse_args()
    design = json.loads((HERE / "r3_power_design.json").read_text(encoding="utf-8"))
    alpha = Fraction(design["alpha"])
    plans = [
        AuditPlan(settings["n_calibration"], settings["rank"], settings["batch_size"], tuple(settings["windows"]))
        for settings in (design["count_preserving_plan"], design["nonlinear_shift_plan"])
    ]
    count = exact_count_power(ExactAudit(plans[0]), alpha, design["count_preserving_patterns"])
    layouts = {row["id"]: (row["widths"], row["gap"]) for row in design["nonlinear_shift_layouts"]}
    shift = exact_shift_power(
        ExactAudit(plans[1]), alpha, design["shift_root_degree"], layouts,
        likelihood_reference=design["likelihood_reference"],
    )
    evidence = {"target_marginal_size": alpha, "count_preserving": count, "nonlinear_shift": shift}
    outputs = {
        "r3_power.json": json.dumps(evidence, default=str, indent=2) + "\n",
        "r3_power.md": render_report(design, count, shift, plans),
    }
    for filename, contents in outputs.items():
        path = HERE / filename
        if args.check:
            if not path.is_file() or path.read_bytes() != contents.encode("utf-8"):
                parser.exit(1, f"stale study output {filename}\n")
        else:
            path.write_text(contents, encoding="utf-8")
    print("R3 power artifacts match." if args.check else "Wrote R3 power artifacts.")


if __name__ == "__main__":
    main()
