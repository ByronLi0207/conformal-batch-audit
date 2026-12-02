"""Exact scan size matching and count-controlled cluster comparisons."""

import argparse
from collections import defaultdict
import csv
from fractions import Fraction
from functools import lru_cache
from io import StringIO
import json
from math import comb, exp, log1p, sqrt
from pathlib import Path
import random
from typing import Iterable, Mapping, Sequence

from conformal_batch_audit import AuditPlan, ExactAudit

HERE = Path(__file__).resolve().parent
ZERO = Fraction(0)
ONE = Fraction(1)
METHODS = (
    "product", "minimum", "count", "scan_conditional", "scan_marginal",
    "longest_run", "gap_chain",
)
LABELS = (
    "Product", "Minimum", "Count", "Scan, conditional", "Scan, marginal",
    "Longest run", "Gap-tolerant chain",
)


def pvalue_mass(support: Iterable[Fraction]) -> Iterable[tuple[Fraction, Fraction]]:
    """Cumulative tail probabilities as a discrete p-value mass function."""
    previous = ZERO
    for p in sorted(set(support)):
        yield p, p - previous
        previous = p


def marginal_scan_mass(audit: ExactAudit) -> dict[Fraction, Fraction]:
    """Mix conditional scan p-value masses under the beta-binomial null."""
    masses = defaultdict(Fraction)
    for k, conditional in enumerate(audit.scan_tails):
        for p, mass in pvalue_mass(conditional.values()):
            masses[p] += audit.count_mass[k] * mass
    return dict(masses)


def matched_boundary(masses: Mapping[Fraction, Fraction], alpha: Fraction) -> tuple[Fraction, Fraction]:
    before = ZERO
    for p, mass in sorted(masses.items()):
        if before + mass >= alpha:
            return p, (alpha - before) / mass
        before += mass
    raise ArithmeticError("null mass did not reach target size")


def rejection_chance(p: Fraction, boundary: tuple[Fraction, Fraction]) -> Fraction:
    cut, gamma = boundary
    return ONE if p < cut else gamma if p == cut else ZERO


def attained_size(
    masses: Iterable[tuple[Fraction, Fraction]], boundary: tuple[Fraction, Fraction],
) -> Fraction:
    return sum((mass * rejection_chance(p, boundary) for p, mass in masses), ZERO)


def gap_chain_length(positions: Iterable[int], allowed_gap: int) -> int:
    """Most misses linked by at most allowed_gap intervening nonmisses."""
    best = chain = 0
    previous = -allowed_gap - 2
    for position in positions:
        chain = chain + 1 if position - previous <= allowed_gap + 1 else 1
        best = max(best, chain)
        previous = position
    return best


@lru_cache(maxsize=None)
def cluster_tails(m: int, k: int, allowed_gap: int) -> tuple[Fraction, ...]:
    """Uniform-word conditional cluster tails for allowed_gap of zero or one."""
    if allowed_gap not in (0, 1):
        raise ValueError("chain gap must be zero or one")
    if k == 0:
        return (ONE,)
    zeros = m - k
    words = comb(m, k)
    weights = []
    for separators in range(min(k - 1, zeros // (allowed_gap + 1)) + 1):
        free = zeros - separators * (allowed_gap + 1)
        short_gaps = k - 1 - separators
        # Choose the short gaps with a zero. Distribute remaining zeros over
        # separator gaps and the two unrestricted gaps at the ends.
        ones = min(free, short_gaps) if allowed_gap else 0
        weights.append(sum(
            comb(short_gaps, used) * comb(free - used + separators + 1, separators + 1)
            for used in range(ones + 1)
        ))
    tails = [ONE, ONE]
    for threshold in range(2, k + 1):
        bounded = 0
        for separators, weight in enumerate(weights):
            # Choose positive cluster sizes with sum k and each < threshold.
            # Inclusion-exclusion removes sizes at or above threshold.
            clusters = separators + 1
            bounded += weight * sum(
                (-1) ** j * comb(clusters, j) * comb(k - 1 - j * (threshold - 1), separators)
                for j in range(min(clusters, (k - clusters) // (threshold - 1)) + 1)
            )
        tails.append(Fraction(words - bounded, words))
    return tuple(tails)


def bit_word(
    signal: Sequence[int], background: Sequence[int], widths: Sequence[int], gap: int, start: int,
) -> tuple[int, ...]:
    """Fill shifted blocks and their complement from separate score streams."""
    bits = list(background[:start])
    shifted = 0
    ordinary = start
    for width in widths:
        if shifted:
            bits.extend(background[ordinary:ordinary + gap])
            ordinary += gap
        bits.extend(signal[shifted:shifted + width])
        shifted += width
    bits.extend(background[ordinary:])
    return tuple(bits)


class MatchedRules:
    def __init__(self, audit: ExactAudit, alpha: Fraction):
        self.audit = audit
        self.alpha = alpha
        self.m = audit.plan.batch_size
        self.scan_masses = marginal_scan_mass(audit)
        self.scan_boundary = matched_boundary(self.scan_masses, alpha)
        self.marginal_support = {
            "product": tuple(pvalue_mass(audit.joint_tails["product"].values())),
            "minimum": tuple(pvalue_mass(audit.joint_tails["min"].values())),
            "count": tuple(pvalue_mass(audit.count_tails)),
            "scan_marginal": tuple(self.scan_masses.items()),
        }
        self.global_boundaries = {
            "product": audit.boundary("product", alpha),
            "minimum": audit.boundary("min", alpha),
            "count": audit.boundary("count", alpha),
            "scan_marginal": self.scan_boundary,
        }
        self.cluster_rows = {
            method: tuple(cluster_tails(self.m, k, gap) for k in range(self.m + 1))
            for method, gap in (("longest_run", 0), ("gap_chain", 1))
        }
        self.conditional_support = {
            "scan_conditional": tuple(tuple(pvalue_mass(row.values())) for row in audit.scan_tails),
            **{method: tuple(tuple(pvalue_mass(row)) for row in rows)
               for method, rows in self.cluster_rows.items()},
        }
        self.conditional_boundaries = {
            method: tuple(matched_boundary(dict(row), alpha) for row in rows)
            for method, rows in self.conditional_support.items() if method != "scan_conditional"
        }
        self.conditional_boundaries["scan_conditional"] = tuple(
            audit.boundary("scan", alpha, k) for k in range(self.m + 1)
        )

    def matched_sizes(self):
        sizes = {
            method: attained_size(masses, self.global_boundaries[method])
            for method, masses in self.marginal_support.items()
        }
        for method, rows in self.conditional_support.items():
            conditional = tuple(attained_size(row, boundary) for row, boundary in
                                zip(rows, self.conditional_boundaries[method]))
            assert set(conditional) == {self.alpha}
            sizes[method] = sum(mass * size for mass, size in zip(self.audit.count_mass, conditional))
        return sizes

    def ordinary_sizes(self):
        result = {
            method: self.audit.null_size(core_method, self.alpha)
            for method, core_method in (("product", "product"), ("minimum", "min"),
                                        ("count", "count"), ("scan_conditional", "scan"))
        }
        for method in self.cluster_rows:
            result[method] = sum(
                p_k * sum(mass for p, mass in row if p <= self.alpha)
                for p_k, row in zip(self.audit.count_mass, self.conditional_support[method])
            )
        return {**result, "scan_marginal": result["scan_conditional"]}

    def marginal_scan_size_by_count(self):
        return tuple(attained_size(row, self.scan_boundary) for row in
                     self.conditional_support["scan_conditional"])

    @lru_cache(maxsize=16000)
    def chances(self, word: tuple[int, ...]) -> tuple[tuple[bool, ...], tuple[Fraction, ...]]:
        result = self.audit.evaluate(word)
        k = result.miss_count
        positions = [i for i, bit in enumerate(word) if bit]
        values = (
            result.p_product, result.p_min, result.p_count, result.p_scan, result.p_scan,
            self.cluster_rows["longest_run"][k][gap_chain_length(positions, 0)],
            self.cluster_rows["gap_chain"][k][gap_chain_length(positions, 1)],
        )
        matched = tuple(
            rejection_chance(p, self.global_boundaries[method] if method in self.global_boundaries
                             else self.conditional_boundaries[method][k])
            for method, p in zip(METHODS, values)
        )
        return tuple(p <= self.alpha for p in values), matched

    def exact_pattern_power(self, clusters: int, gap: int) -> dict[str, dict[str, Fraction]]:
        powers = {mode: dict.fromkeys(METHODS, ZERO) for mode in ("ordinary", "matched")}
        for k, mass in enumerate(self.audit.count_mass):
            pieces = min(k, clusters)
            if pieces:
                width, remainder = divmod(k, pieces)
                widths = tuple(width + (i < remainder) for i in range(pieces))
            else:
                widths = ()
            available_gap = min(gap, (self.m - k) // (pieces - 1)) if pieces > 1 else 0
            word = bit_word([1] * k, [0] * (self.m - k), widths, available_gap, 0)
            for mode, chances in zip(("ordinary", "matched"), self.chances(word)):
                for method, chance in zip(METHODS, chances):
                    powers[mode][method] += mass * chance
        return powers


def replay_discordances():
    with (HERE / "r1_paired.csv").open(newline="", encoding="utf-8") as file:
        row = next(row for row in csv.DictReader(file) if row["design"] == "reference_replay"
                   and row["mode"] == "operational" and row["comparator"] == "scan")
    n, up, down = (int(row[key]) for key in ("replicates", "product_only", "comparator_only"))
    discordances = up + down
    # Invert the lower binomial tail to bound P(any discordance) from above.
    # This only needs a few terms here. The first term uses log1p for stability.
    lo, hi = 0.0, 1.0
    for _ in range(60):
        mid = (lo + hi) / 2
        term = exp(n * log1p(-mid))
        cdf = term
        for i in range(1, discordances + 1):
            term *= (n - i + 1) * mid / (i * (1 - mid))
            cdf += term
        if cdf > 0.05:
            lo = mid
        else:
            hi = mid
    return {"replicates": n, "product_only": up, "scan_only": down,
            "discordance_upper_95": hi}


def simulate(design, rules):
    settings = design["plan"]
    reps = design["replicates"]
    rng = random.Random(design["seed"])
    cases = design["shifted_patterns"]
    budget = sum(cases[0]["widths"])
    assert all(sum(case["widths"]) == budget for case in cases)
    flags_by_case = {"null": []}
    flags_by_case.update((case["id"], []) for case in cases)
    for _ in range(reps):
        cutoff = rng.betavariate(settings["rank"], settings["n_calibration"] + 1 - settings["rank"])
        scores = [rng.random() for _ in range(rules.m)]
        signal = [int(s > cutoff - design["additive_shift"]) for s in scores[:budget]]
        background = [int(s > cutoff) for s in scores[budget:]]
        auxiliary = rng.random()
        offset = rng.random()
        words = {"null": tuple(int(s > cutoff) for s in scores)}
        for case in cases:
            widths, gap = case["widths"], case["gap"]
            span = budget + gap * (len(widths) - 1)
            words[case["id"]] = bit_word(signal, background, widths, gap,
                                         int(offset * (rules.m - span + 1)))
        assert all(sum(word) == sum(signal) + sum(background)
                   for scenario, word in words.items() if scenario != "null")
        for scenario, word in words.items():
            _, chances = rules.chances(word)
            flags_by_case[scenario].append(tuple(auxiliary < float(chance) for chance in chances))
    result = []
    for scenario, flags in flags_by_case.items():
        for i, method in enumerate(METHODS):
            hits = sum(trial[i] for trial in flags)
            up = sum(trial[0] and not trial[i] for trial in flags)
            down = sum(trial[i] and not trial[0] for trial in flags)
            rate = hits / reps
            delta = (up - down) / reps
            rate_mcse = sqrt(rate * (1 - rate) / reps)
            paired_mcse = sqrt(((up + down) / reps - delta**2) / (reps - 1))
            result.append({"scenario": scenario, "method": method, "replicates": reps, "rejects": hits,
                           "rate": rate, "rate_mcse": rate_mcse, "product_only": up, "method_only": down,
                           "product_minus_method": delta, "paired_mcse": paired_mcse})
            if scenario == "null":
                alpha = float(rules.alpha)
                assert abs(rate - alpha) <= 6 * sqrt(alpha * (1 - alpha) / reps)
    return result


def percent(rate, digits=2):
    return f"{100 * float(rate):.{digits}f}%"


def table_row(label, values):
    return "| " + " | ".join([label, *values]) + " |"


def render_report(design, rules, exact, replay, simulated):
    contiguous = exact["one_contiguous_run"]
    ordinary = contiguous["ordinary"]
    matched = contiguous["matched"]
    ordinary_difference = float(100 * (ordinary["product"] - ordinary["scan_conditional"]))
    cutoff, probability = rules.scan_boundary
    most_liberal_k, largest_size = max(enumerate(rules.marginal_scan_size_by_count()), key=lambda x: x[1])
    rows = {(row["scenario"], row["method"]): row for row in simulated}
    table_header = "\n".join((table_row("Layout", LABELS), table_row("---", ["---:"] * len(METHODS))))
    ordinary_sizes = rules.ordinary_sizes()
    null = table_row("Ordinary null size", [percent(ordinary_sizes[m], 3) for m in METHODS])
    exact_labels = {
        "one_contiguous_run": "One contiguous run",
        "two_runs_one_gap": "Two balanced runs, one nonmiss between them",
        "two_runs_separated": "Two balanced runs, up to eight nonmisses between them",
    }
    exact_table = "\n".join(
        table_row(exact_labels[case], [percent(power["matched"][method]) for method in METHODS])
        for case, power in exact.items()
    )
    simulated_labels = {
        "null": "No added shift",
        "one_block": "One block of eight",
        "two_blocks_separated": "Two blocks of four, gap of eight",
        "four_blocks_interrupted": "Four blocks of two, gaps of one",
        "four_blocks_separated": "Four blocks of two, gaps of eight",
    }
    simulated_table = "\n".join(
        table_row(label, [percent(rows[case, method]["rate"], 3) for method in METHODS])
        for case, label in simulated_labels.items()
    )
    paired = rows["one_block", "scan_marginal"]
    max_se = max(row["rate_mcse"] for row in simulated)
    bound = 100 * replay["discordance_upper_95"]
    replay_delta = 100 * (replay["product_only"] - replay["scan_only"]) / replay["replicates"]
    return f"""# Marginal scan matching and separated clusters

The [fixed design file](r2_design.json) uses 39 calibration scores, the 36th order statistic, a batch of 40 and scan widths 4 and 7. The reference size is 5%. This addendum distinguishes two exact ways to match the scan to the product and adds clustered alternatives that hold the miss total or the score shift budget fixed.

## Two ways to match scan size

Given `K=k`, successive attainable scan p-values `s₁ < s₂ < …` are their own cumulative probabilities. The probability mass at `sⱼ` is `sⱼ − sⱼ₋₁`, starting from `s₀ = 0`. The conditional scan rejects with exact probability 5% under the uniform word law at every fixed `k`. The marginal scan weights each conditional mass by the beta-binomial probability of `K=k`, pools masses at identical p-values, and uses one cutoff for all counts. If `F` is this pooled CDF and `b` is its first support point reaching 5%, reject below `b` and reject at `b` with probability `(0.05 − F(b−)) / (F(b) − F(b−))`.

The marginal raw scan p-value cutoff is `{cutoff}` with boundary rejection probability {percent(probability, 4)}. Its integrated null rejection probability is exactly 5%. Its conditional size varies with `K` and reaches {percent(largest_size)} at `K={most_liberal_k}`. The conditional and marginal scan therefore spend their size differently despite using the same scan statistic. Product, minimum and count also use marginal boundaries. The two run baselines use conditional boundaries.

## The original contiguous experiment

The archived [paired replay](r1_paired.csv) has {replay['product_only']} product-only and {replay['scan_only']} scan-only ordinary decisions in {replay['replicates']:,} trials. The paired estimate is {replay_delta:+.3f} percentage points. With so few discordances, a finite-sample 95% interval for the simulation contrast follows by inverting the binomial tail for the total discordance rate. The one-sided upper bound is {bound:.5f} percentage points and the absolute contrast is at most the total discordance rate, giving the conservative interval [−{bound:.5f}, +{bound:.5f}] percentage points.

For a fully contiguous run, the scan maxima at widths `w` are `min(K,w)` and the run length is `K`. Integrating each ordinary decision against the beta-binomial count mass gives product power {percent(ordinary['product'], 5)} and scan power {percent(ordinary['scan_conditional'], 5)}. The exact difference is **{ordinary_difference:+.5f} percentage points**. In this design the ordinary decisions differ precisely for `K ≥ 19`, when only product rejects. At exact matched size, scan power is {percent(matched['scan_conditional'])} under conditional matching and {percent(matched['scan_marginal'])} under marginal matching. Product power is {percent(matched['product'])} and longest-run power is {percent(matched['longest_run'])}. The old replay used conditional matching.

{table_header}
{null}

The ordinary scan columns share the same decision rule `p_scan ≤ 0.05`. Every randomized comparator attains exactly 5% under the reference null.

## Exact count-preserving clusters

Draw `K` from the same beta-binomial distribution under every layout. For the two-run alternatives, divide misses as evenly as possible and assign the extra miss to the first run when `K` is odd. Use a single run when `K=1`. Shorten the specified gap if fewer than that many nonmisses are available. With fixed run widths and gap, translation inside the batch preserves the statistics, so averaging over `K` gives exact power. Count power equals its 5% size in every layout.

{table_header}
{exact_table}

The gap-tolerant chain counts misses connected by at most one intervening nonmiss. Its conditional exact tail uses a composition of `K` misses into chain sizes and an allocation of the `m−K` nonmisses to internal gaps and the two ends. Inclusion–exclusion counts the compositions with every chain below the observed size. The longest-run baseline is the version with zero allowed interior nonmisses. Exhaustive short-word enumeration checks both tail calculations.

A one-nonmiss interruption substantially reduces longest-run power while leaving gap-tolerant chain power at {percent(exact['two_runs_one_gap']['matched']['gap_chain'])}. For runs separated by up to eight nonmisses, every method's power falls relative to the single-run layout or stays at its count-only level. The ranking of conditional and marginal scan reverses between the single-run and widely separated layouts.

## Equal shift budget

In {design['replicates']:,} paired simulations, calibration and background scores are independent uniforms. Each shifted layout adds {design['additive_shift']:.2f} to eight score draws, for a total shift of {8 * design['additive_shift']:.2f}. Reusing the same shifted and unshifted scores across layouts fixes the realized miss count within that trial. Each layout starts uniformly among positions where its full span fits. Layouts share an offset draw and every comparison shares its boundary uniform. The table gives simulated rejection rates at exactly matched null size.

{table_header}
{simulated_table}

Product power falls as the same signal moves from one block to multiple separated blocks. For four widely separated blocks, count has the highest power among the compared rules. Gap tolerance helps relative to an unbroken longest run for four blocks separated by a single position. Shifted scores can fall below the cutoff, creating further gaps in the realized word. For the single shifted block, the estimated product advantage over the marginal scan is {100 * paired['product_minus_method']:+.3f} percentage points with paired Monte Carlo standard error {100 * paired['paired_mcse']:.3f} points. The largest individual-rate Monte Carlo standard error in the table is {100 * max_se:.3f} points.

The exact calculations apply to the stated exchangeable reference null and the constructed alternatives. The simulations estimate comparative power for these synthetic score layouts. Prospective alert frequency and intervention value remain open. An operational study would register the scoring model, calibration and batch schedule, alert rule and action criteria, then evaluate false alerts in stable periods and detections against independently labeled incidents while accounting for reuse of calibration data.

[Design](r2_design.json) · [Exact rates and boundaries](r2_study.json) · [Simulated rates and paired discordances](r2_power.csv)

Run `uv run --locked python -B validation/r2_study.py` to reproduce the artifacts, or add `--check` to compare them without writing.
"""


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="compare the generated artifacts without writing")
    args = parser.parse_args()
    design = json.loads((HERE / "r2_design.json").read_text(encoding="utf-8"))
    plan = design["plan"]
    archived = json.loads((HERE / "design.json").read_text(encoding="utf-8"))
    assert plan == archived["plan"]
    audit = ExactAudit(AuditPlan(plan["n_calibration"], plan["rank"], plan["batch_size"], tuple(plan["windows"])))
    rules = MatchedRules(audit, Fraction(plan["alpha"]))
    matched_sizes = rules.matched_sizes()
    assert set(matched_sizes.values()) == {rules.alpha}
    exact = {case["id"]: rules.exact_pattern_power(case["clusters"], case["gap"])
             for case in design["exact_patterns"]}
    contiguous = exact["one_contiguous_run"]["ordinary"]
    difference = contiguous["product"] - contiguous["scan_conditional"]
    assert difference == audit.count_tails[19]
    replay = replay_discordances()
    simulated = simulate(design, rules)
    csv_buffer = StringIO()
    writer = csv.DictWriter(csv_buffer, fieldnames=tuple(simulated[0]), lineterminator="\n")
    writer.writeheader()
    writer.writerows(simulated)
    exact_json = {
        "ordinary_null_sizes": rules.ordinary_sizes(),
        "matched_null_sizes": matched_sizes,
        "marginal_scan_boundary": dict(zip(("raw_conditional_p_cutoff", "reject_at_boundary"), rules.scan_boundary)),
        "marginal_scan_size_by_count": dict(enumerate(rules.marginal_scan_size_by_count())),
        "exact_pattern_power": exact,
        "original_ordinary_product_minus_scan": difference,
        "original_replay": replay,
    }
    outputs = {
        "r2_study.md": render_report(design, rules, exact, replay, simulated),
        "r2_study.json": json.dumps(exact_json, default=str, indent=2) + "\n",
        "r2_power.csv": csv_buffer.getvalue(),
    }
    for filename, contents in outputs.items():
        path = HERE / filename
        if args.check:
            if not path.is_file() or path.read_bytes() != contents.encode("utf-8"):
                parser.exit(1, f"stale study output {filename}\n")
        else:
            path.write_text(contents, encoding="utf-8")
    print("Study artifacts match." if args.check else "Wrote study artifacts.")


if __name__ == "__main__":
    main()
