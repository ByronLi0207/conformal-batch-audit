"""Distinguish serial dependence in calibration, in audit and across the split."""

import argparse
from fractions import Fraction
from itertools import product
import json
from math import sqrt
from pathlib import Path
import random
from typing import Sequence

from conformal_batch_audit import AuditPlan, ExactAudit

from .study import METHODS as STUDY_METHODS, Decisions, bit_pattern


HERE = Path(__file__).resolve().parent
METHODS = ("product", "count")
MODES = ("ordinary", "matched")
METRICS = tuple(product(MODES, METHODS))
STUDY_INDICES = tuple(STUDY_METHODS.index(method) for method in METHODS)


def ar_scores(innovations: Sequence[float], n: int,
              coefficients: tuple[float, float, float]) -> list[float]:
    """Generate absolute Gaussian scores with separate transition coefficients."""
    within_calibration, boundary, within_audit = (
        (phi, sqrt(1 - phi * phi)) for phi in coefficients
    )
    value = innovations[0]
    scores = [abs(value)]
    for i, innovation in enumerate(innovations[1:], start=1):
        phi, scale = within_calibration if i < n else boundary if i == n else within_audit
        value = phi * value + scale * innovation
        scores.append(abs(value))
    return scores


def ordering_stress(audit: ExactAudit, alpha: Fraction) -> dict:
    """Compute attained sizes after audit rows are ordered by a score proxy."""
    plan = audit.plan
    sorted_rates = dict.fromkeys(METHODS, Fraction(0))
    for k, mass in enumerate(audit.count_mass):
        word = (0,) * (plan.batch_size - k) + (1,) * k
        decision = audit.evaluate(word)
        for method in METHODS:
            if getattr(decision, f"p_{method}") <= alpha:
                sorted_rates[method] += mass

    return {
        case: {method: {"exact": str(rate), "value": float(rate)} for method, rate in rates.items()}
        for case, rates in (
            ("exchangeable", {method: audit.null_size(method, alpha) for method in METHODS}),
            ("ordered_by_score", sorted_rates),
        )
    }


def ar_stress(audit: ExactAudit, alpha: Fraction, replicates: int, seed: int) -> list[dict]:
    """Compare eight transition settings using paired innovations and boundary uniforms."""
    decide = Decisions(audit, alpha)
    plan = audit.plan
    n, m = plan.n_calibration, plan.batch_size
    scenarios = tuple(product((0.0, 0.6), repeat=3))
    counters = {coefficients: [[0, 0] for _ in METRICS] for coefficients in scenarios}
    rng = random.Random(seed)
    boundary_rng = random.Random(seed + 1)
    for _ in range(replicates):
        innovations = tuple(rng.gauss(0.0, 1.0) for _ in range(n + m))
        boundary_draw = boundary_rng.random()
        for coefficients in scenarios:
            scores = ar_scores(innovations, n, coefficients)
            cutoff = sorted(scores[:n])[plan.rank - 1]
            chances, fixed = decide.by_pattern(bit_pattern(scores[n:], cutoff))
            decisions = tuple(fixed[i] for i in STUDY_INDICES) + tuple(
                boundary_draw < chances[i] for i in STUDY_INDICES
            )
            if coefficients == scenarios[0]:
                baseline = decisions
            for counter, decision, reference in zip(counters[coefficients], decisions, baseline):
                counter[0] += decision
                counter[1] += decision != reference

    rows = []
    for coefficients, comparison in counters.items():
        row = {"phi": dict(zip(("calibration", "boundary", "audit"), coefficients))}
        row.update({mode: {} for mode in MODES})
        for index, ((mode, method), (hits, discordant)) in enumerate(zip(METRICS, comparison)):
            rate = hits / replicates
            difference = (hits - counters[scenarios[0]][index][0]) / replicates
            row[mode][method] = {
                "alarms": hits,
                "rate": rate,
                "mcse": sqrt(rate * (1 - rate) / replicates),
                "difference_from_iid": difference,
                "paired_mcse": sqrt(max(0, discordant / replicates - difference ** 2) / (replicates - 1)),
            }
        rows.append(row)
    return rows


def results() -> dict:
    original = json.loads((HERE / "design.json").read_text(encoding="utf-8"))
    specification = original["plan"].copy()
    alpha = Fraction(specification.pop("alpha"))
    audit = ExactAudit(AuditPlan(**specification))
    reps, seed = original["replicates"], original["seed"] + 1
    return {
        "plan": original["plan"],
        "replicates": reps,
        "innovation_seed": seed,
        "boundary_uniform_seed": seed + 1,
        "order": ordering_stress(audit, alpha),
        "dependence": ar_stress(audit, alpha, reps, seed),
    }


def render(data: dict) -> str:
    plan = data["plan"]
    nominal = float(Fraction(plan["alpha"]))
    unordered, ordered = (data["order"][case] for case in ("exchangeable", "ordered_by_score"))
    lines = [
        "# Ordering and dependence stress",
        "",
        f"The reference design uses {plan['n_calibration']} calibration scores, rank {plan['rank']}, "
        f"{plan['batch_size']} audit positions and scan widths {', '.join(map(str, plan['windows']))}.",
        "",
        "## Exact risk after sorting",
        "",
        "Draw independent continuous scores. Give each audit row a covariate, available when "
        "ordering the audit, that equals its eventual score. Sort the audit rows by this covariate. "
        "At every miss count, the misses now form one run at the end. Average the decision for "
        "that word over the original beta-binomial miss-count law.",
        "",
        f"At the ordinary {nominal:.0%} cutoff, the exact product alarm probability rises from "
        f"{unordered['product']['value']:.2%} to {ordered['product']['value']:.2%}. The exact count "
        f"alarm probability is {ordered['count']['value']:.2%} with either ordering. The ordering rule "
        "can be fixed ahead of time even when it induces a nonexchangeable sequence. Any inference "
        "using the placement of misses requires a valid model for those ordered scores.",
        "",
        "## Separate transitions in a Gaussian stress study",
        "",
        "Start the latent signed process at a standard normal draw. Each transition multiplies the "
        "preceding value by its coefficient and adds a new standard normal innovation scaled by "
        "the square root of one minus the squared coefficient. The scores are absolute values, "
        "so every scenario has the same marginal score distribution. The three coefficients govern "
        "calibration-internal transitions, the link between the last calibration score and the "
        "first audit score, and audit-internal transitions, respectively.",
        "",
        f"Each scenario uses {data['replicates']:,} trials. The {data['innovation_seed']} seed "
        f"pairs Gaussian innovations across scenarios and the {data['boundary_uniform_seed']} seed "
        "pairs boundary uniforms across scenarios and rules. The ordinary columns apply the nominal "
        f"p-value cutoff. The randomized columns give both rules exactly {nominal:.0%} size under "
        "the independent reference law. Parentheses are Monte Carlo standard errors in percentage "
        "points. JSON also records paired changes and standard errors against the independent case. "
        "The all-zero and all-0.6 ordinary rows reuse the original study's innovation stream and "
        "reproduce its estimates. The split-transition scenarios extend that paired simulation.",
        "",
        "| Calibration | Boundary | Audit | Ordinary product | Ordinary count | Matched product | Matched count |",
        "| ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for row in data["dependence"]:
        fields = [f"{phi:g}" for phi in row["phi"].values()]
        for mode, method in METRICS:
            estimates = row[mode][method]
            fields.append(f"{estimates['rate']:.2%} ({100 * estimates['mcse']:.2f})")
        lines.append("| " + " | ".join(fields) + " |")
    lines += [
        "",
        "These scenarios examine sensitivity to specified departures from independence. "
        "Audit-side dependence permits clustering directly, calibration-side dependence can change "
        "cutoff variability, and the boundary link can couple the cutoff to early audit scores. "
        "With dependence confined to calibration, the audit positions remain exchangeable "
        "conditional on the cutoff and count. The count component still uses the calibration "
        "distribution, so its marginal alarm rate can change. The reported rates are simulation "
        "outcomes for these transition settings.",
        "",
        "[Exact sorting calculation, simulated risks and paired errors](r4_dependence.json)",
        "",
    ]
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="verify without writing")
    args = parser.parse_args()
    data = results()
    for name, payload in (("r4_dependence.json", json.dumps(data, indent=2) + "\n"),
                          ("r4_dependence.md", render(data))):
        path = HERE / name
        if args.check:
            if path.read_text(encoding="utf-8") != payload:
                parser.error(f"{name} has changed")
        else:
            path.write_text(payload, encoding="utf-8")
    exact = data["order"]["ordered_by_score"]["product"]["value"]
    print(f"Dependence: {len(data['dependence'])} paired scenarios, "
          f"{data['replicates']:,} trials each. Score sorting gives {exact:.6%} exact product risk.")


if __name__ == "__main__":
    main()
