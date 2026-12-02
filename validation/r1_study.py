"""Compare operational and size-matched audits across fixed designs."""

import argparse
import csv
from dataclasses import dataclass, field
from fractions import Fraction
from functools import lru_cache
from io import StringIO
from itertools import product
import json
from math import comb, sqrt
from pathlib import Path
import random

from conformal_batch_audit import AuditPlan, ExactAudit
from study import Decisions, METHODS, bit_pattern, popcount

HERE = Path(__file__).resolve().parent
COMPETITORS = METHODS + ("longest_run",)
MODES = ("operational", "size_matched")


def longest_run(bits: int) -> int:
    length = 0
    while bits:
        length += 1
        bits &= bits >> 1
    return length


def run_tails(m: int, k: int) -> tuple[Fraction, ...]:
    """Conditional upper tails for the longest consecutive run of misses."""
    slots = m - k + 1
    words = comb(m, k)
    tails = [Fraction(1)]
    for run in range(1, k + 1):
        # A word has one nonnegative run length for each gap around its zeros.
        # Inclusion-exclusion counts words whose every gap has length < run.
        bounded = sum(
            (-1) ** j * comb(slots, j) * comb(m - j * run, slots - 1)
            for j in range(min(slots, k // run) + 1)
        )
        tails.append(Fraction(words - bounded, words))
    return tuple(tails)


def check_run_tails() -> int:
    checked = 0
    for m in range(1, 9):
        buckets = [[] for _ in range(m + 1)]
        for word in product((0, 1), repeat=m):
            bits = sum(bit << i for i, bit in enumerate(word))
            brute = max(map(len, "".join(map(str, word)).split("0")))
            assert longest_run(bits) == brute
            buckets[sum(word)].append(brute)
            checked += 1
        for k, runs in enumerate(buckets):
            assert run_tails(m, k) == tuple(
                Fraction(sum(value >= run for value in runs), len(runs))
                for run in range(k + 1)
            )
    return checked


def exact_boundary(support: tuple[Fraction, ...], alpha: Fraction) -> tuple[Fraction, Fraction]:
    below = max((value for value in support if value < alpha), default=Fraction(0))
    at = min(value for value in support if value >= alpha)
    gamma = (alpha - below) / (at - below)
    assert below + gamma * (at - below) == alpha
    return at, gamma


class StudyDecisions:
    def __init__(self, audit: ExactAudit, alpha: Fraction):
        self.core = Decisions(audit, alpha)
        m = audit.plan.batch_size
        self.run_matched = []
        self.run_operational = []
        self.run_boundaries = []
        conditional_sizes = []
        for k in range(m + 1):
            tails = run_tails(m, k)
            boundary, gamma = exact_boundary(tails, alpha)
            self.run_boundaries.append((boundary, gamma))
            self.run_matched.append(tuple(
                1.0 if p < boundary else float(gamma) if p == boundary else 0.0
                for p in tails
            ))
            self.run_operational.append(tuple(p <= alpha for p in tails))
            conditional_sizes.append(max((p for p in tails if p <= alpha), default=Fraction(0)))
        longest_size = sum(p * size for p, size in zip(audit.count_mass, conditional_sizes))
        self.operational_size = {
            **{method: audit.null_size(method, alpha) for method in METHODS},
            "longest_run": longest_size,
        }
        assert all(size <= alpha for size in self.operational_size.values())

    def exact_pure_clustering(self) -> dict[str, dict[str, Fraction]]:
        """Integrate rejection over the original miss count for one contiguous run."""
        audit, alpha = self.core.audit, self.core.alpha
        result = {mode: dict.fromkeys(COMPETITORS, Fraction(0)) for mode in MODES}
        for k, mass in enumerate(audit.count_mass):
            # Every placement of one contiguous run has these same maxima.
            maxima = tuple(min(k, width) for width in audit.plan.windows)
            values = audit._pvalues_for_attainable_maxima(k, maxima)
            values["longest_run"] = run_tails(audit.plan.batch_size, k)[k]
            for method in COMPETITORS:
                p = values[method]
                if p <= alpha:
                    result["operational"][method] += mass
                cut, gamma = (self.run_boundaries[k] if method == "longest_run"
                              else self.core.cuts[method][k])
                if p < cut:
                    result["size_matched"][method] += mass
                elif p == cut:
                    result["size_matched"][method] += gamma * mass
        return result

    @lru_cache(maxsize=60000)
    def by_pattern(self, bits: int) -> tuple[tuple[bool, ...], tuple[float, ...]]:
        matched, operational = self.core.by_pattern(bits)
        k, run = popcount(bits), longest_run(bits)
        return (
            (*operational[:len(METHODS)], self.run_operational[k][run]),
            (*matched, self.run_matched[k][run]),
        )

    def clear(self) -> None:
        self.by_pattern.cache_clear()
        self.core.by_pattern.cache_clear()
        self.core.by_features.cache_clear()


@dataclass
class Rejections:
    hits: list[int] = field(default_factory=lambda: [0] * len(COMPETITORS))
    product_only: list[int] = field(default_factory=lambda: [0] * len(COMPETITORS))
    comparator_only: list[int] = field(default_factory=lambda: [0] * len(COMPETITORS))

    def record(self, flags: tuple[bool, ...]) -> None:
        for i, flag in enumerate(flags):
            self.hits[i] += flag
            self.product_only[i] += flags[0] and not flag
            self.comparator_only[i] += flag and not flags[0]

    def summarize(self, context: dict, reps: int) -> tuple[list[dict], list[dict]]:
        power, paired = [], []
        for i, method in enumerate(COMPETITORS):
            rate = self.hits[i] / reps
            power.append({**context, "method": method, "rejects": self.hits[i], "rate": rate,
                          "mcse": sqrt(rate * (1 - rate) / reps)})
            if i:
                up, down = self.product_only[i], self.comparator_only[i]
                delta = (up - down) / reps
                assert up - down == self.hits[0] - self.hits[i]
                se = sqrt(max(0.0, (up + down) / reps - delta * delta) / (reps - 1))
                paired.append({**context, "comparator": method, "product_only": up,
                               "comparator_only": down, "difference": delta, "mcse": se,
                               "mc_lower": delta - 1.96 * se, "mc_upper": delta + 1.96 * se})
        return power, paired


def record(results: dict[str, Rejections], decision: StudyDecisions, bits: int, u: float) -> None:
    fixed, chances = decision.by_pattern(bits)
    results["operational"].record(fixed)
    results["size_matched"].record(tuple(u < chance for chance in chances))


def simulate_design(
    specification: dict, scenarios: list[dict], reps: int, alpha: Fraction,
) -> tuple[list[dict], list[dict], dict, dict]:
    n, rank, m = (specification[key] for key in ("n", "rank", "m"))
    audit = ExactAudit(AuditPlan(n, rank, m, tuple(specification["windows"])))
    decision = StudyDecisions(audit, alpha)
    rng = random.Random(specification["seed"])
    results = {case["id"]: {mode: Rejections() for mode in MODES} for case in scenarios}
    backgrounds = sorted({case["background"] for case in scenarios})
    widths = sorted({case["width"] for case in scenarios if case["width"]})
    shifts = sorted({(case["background"], case["burst"]) for case in scenarios if case["width"]})
    for _ in range(reps):
        cutoff = rng.betavariate(rank, n + 1 - rank)
        scores = [rng.random() for _ in range(m)]
        u = rng.random()
        base = {gap: bit_pattern(scores, cutoff - gap) for gap in backgrounds}
        extra = {(gap, burst): bit_pattern(scores, cutoff - gap - burst) for gap, burst in shifts}
        blocks = {w: ((1 << w) - 1) << rng.randrange(m - w + 1) for w in widths}
        k = popcount(base[0.0])
        packed = ((1 << k) - 1) << rng.randrange(m - k + 1)
        mix = rng.random()
        for case in scenarios:
            gap, width, burst = (case[key] for key in ("background", "width", "burst"))
            bits = base[gap]
            if width:
                bits |= blocks[width] & extra[gap, burst]
            if mix < case["cluster_probability"]:
                bits = packed
            record(results[case["id"]], decision, bits, u)

    power, paired = [], []
    for case in scenarios:
        for mode in MODES:
            stats = results[case["id"]][mode]
            if case["cluster_probability"]:
                assert stats.hits[2] == results["null"][mode].hits[2]
            context = {"design": specification["id"], "scenario": case["id"],
                       "mode": mode, "replicates": reps}
            rows, diffs = stats.summarize(context, reps)
            power.extend(rows)
            paired.extend(diffs)
    exact_sizes = {"operational": decision.operational_size,
                   "size_matched": dict.fromkeys(COMPETITORS, alpha)}
    exact_power = decision.exact_pure_clustering()
    for cases, target in (("null", exact_sizes), ("pure_clustering", exact_power)):
        for mode in MODES:
            for i, method in enumerate(COMPETITORS):
                expected = target[mode][method]
                rate = results[cases][mode].hits[i] / reps
                se = sqrt(float(expected * (1 - expected)) / reps)
                assert abs(rate - float(expected)) <= 6 * se + 1 / reps, (
                    specification["id"], cases, mode, method,
                )
    decision.clear()
    return power, paired, exact_sizes, exact_power


def replay_reference(design: dict) -> tuple[list[dict], list[dict]]:
    """Use the original trial stream for its all-contiguous cluster case."""
    settings = design["plan"]
    n, rank, m = (settings[key] for key in ("n_calibration", "rank", "batch_size"))
    audit = ExactAudit(AuditPlan(n, rank, m, tuple(settings["windows"])))
    decision = StudyDecisions(audit, Fraction(settings["alpha"]))
    rng = random.Random(design["seed"])
    results = {mode: Rejections() for mode in MODES}
    reps = design["replicates"]
    for _ in range(reps):
        cutoff = rng.betavariate(rank, n + 1 - rank)
        scores = [rng.random() for _ in range(m)]
        u = rng.random()
        # Match the original grid's unused burst locations and mixture draw.
        for width in design["burst_widths"]:
            rng.randrange(m - width + 1)
        k = popcount(bit_pattern(scores, cutoff))
        clustered = ((1 << k) - 1) << rng.randrange(m - k + 1)
        rng.random()
        record(results, decision, clustered, u)
    power, paired = [], []
    for mode in MODES:
        context = {"design": "reference_replay", "scenario": "pure_clustering",
                   "mode": mode, "replicates": reps}
        rows, diffs = results[mode].summarize(context, reps)
        power.extend(rows)
        paired.extend(diffs)
    # The original artifact is independent evidence for the shared stream.
    with (HERE / "power.csv").open(newline="", encoding="utf-8") as original:
        expected = {
            row["method"]: int(row["rejects"]) for row in csv.DictReader(original)
            if row["scenario"] == "count-preserving" and float(row["cluster_probability"]) == 1
        }
    for row in power:
        if row["mode"] == "size_matched" and row["method"] in METHODS:
            assert row["rejects"] == expected[row["method"]]
    decision.clear()
    return power, paired


def csv_text(rows: list[dict]) -> str:
    output = StringIO()
    writer = csv.DictWriter(output, fieldnames=list(rows[0]), lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    return output.getvalue()


def exact_table(values: dict) -> dict:
    return {
        name: {mode: {method: str(value) for method, value in metrics.items()}
               for mode, metrics in by_mode.items()}
        for name, by_mode in values.items()
    }


def render_report(design: dict, power: list[dict], paired: list[dict], sizes: dict, words: int) -> str:
    estimates = {(r["design"], r["scenario"], r["mode"], r["method"]): r["rate"] for r in power}
    deltas = {(r["design"], r["scenario"], r["mode"], r["comparator"]): r for r in paired}
    alpha = float(Fraction(design["alpha"]))
    target = float(Fraction(design["calibration_coverage"]))
    replay_reps = power[-1]["replicates"]
    replay_pair = deltas["reference_replay", "pure_clustering", "operational", "scan"]
    discordances = replay_pair["product_only"] + replay_pair["comparator_only"]
    lines = [
        "# Operational and size-matched power across audit designs",
        "",
        f"The [fixed design file](r1_design.json) specifies {len(design['designs'])} audit designs,"
        f" {len(design['scenarios'])} scenarios, and {design['replicates_per_design_scenario']:,}"
        " replicates per design and scenario. Relative to the reference design, each change"
        " varies calibration size, batch size or the available windows. The calibration rank"
        f" targets {target:.0%} marginal coverage in every design. Each trial uses the same scores,"
        " burst locations and boundary uniform across methods within that design.",
        "",
        f"The operational column uses the shipped decision rule at p ≤ {alpha:g}. Its attained null"
        " size varies across discrete tests. The size-matched column uses exact randomized"
        f" boundaries and gives each rule null size {alpha:.0%}. The count-preserving alternatives move"
        " an unchanged number of misses into a single contiguous run with the declared mixture"
        " probability. Count decisions are identical to their null decisions on each paired draw.",
        "",
        "## Comparison with a longest-run baseline",
        "",
        "Given the total K, the longest-run p-value compares the observed longest run of ones"
        " to uniformly placed misses. For a word of length m with k ones, the m−k zeros create"
        " m−k+1 runs with nonnegative lengths summing to k. Apply inclusion–exclusion to count"
        " assignments in which every run length is smaller than the observed run. This gives"
        " its exact conditional upper tail and allows matching the randomized size within"
        f" each count stratum. An independent enumeration validated the tails over {words} short words."
        " The contiguous-run alternatives are especially favorable to this baseline by design.",
        "",
        "## Burst power and attained size",
        "",
        "The table reports product minus minimum power, in percentage points, in the wide"
        " burst without background shift and in the short burst with background shift."
        " Attained sizes are exact probabilities for the nonrandomized product and scan.",
        "",
        "| Design | Calibration n | Batch m | Windows | Exact size, product / scan |"
        " Wide burst, operational / matched | Short burst with background, operational / matched |",
        "| --- | ---: | ---: | --- | --- | --- | --- |",
    ]
    for setting in design["designs"]:
        key = setting["id"]
        exact = sizes[key]["operational"]
        p_size = float(Fraction(exact["product"]))
        s_size = float(Fraction(exact["scan"]))
        def difference(scenario: str, mode: str) -> str:
            return f"{100 * deltas[key, scenario, mode, 'min']['difference']:+.2f}"
        wide = " / ".join(difference("wide_burst", mode) for mode in MODES)
        short = " / ".join(difference("short_burst_with_background", mode) for mode in MODES)
        windows = ", ".join(map(str, setting["windows"]))
        lines.append(
            f"| {key.replace('_', ' ')} | {setting['n']} | {setting['m']} | {windows} |"
            f" {p_size:.2%} / {s_size:.2%} | {wide} | {short} |"
        )
    lines += [
        "",
        "## Replay of the original pure-clustering experiment",
        "",
        f"The following values replay the original seed and its {replay_reps:,} trials with an unchanged"
        " miss total and one contiguous run. The four original matched-size rejection counts"
        " were checked against the archived power table. The matched-size interval describes paired"
        f" Monte Carlo uncertainty in percentage points. For the ordinary decisions, {discordances:,}"
        " trials disagreed. The exact power difference and the finite-sample discordance bound are in the"
        " [cluster study](r2_study.md#the-original-contiguous-experiment).",
        "",
        "| Decision | Product | Scan | Longest run | Product minus scan |",
        "| --- | ---: | ---: | ---: | ---: |",
    ]
    for mode in MODES:
        key = ("reference_replay", "pure_clustering", mode)
        row = deltas[(*key, "scan")]
        interval = f"{100 * row['difference']:+.3f}"
        if mode == "size_matched":
            interval += f" [{100 * row['mc_lower']:+.3f}, {100 * row['mc_upper']:+.3f}]"
        rates = [f"{estimates[(*key, method)]:.3%}" for method in ("product", "scan", "longest_run")]
        lines.append(f"| {mode.replace('_', ' ')} | {' | '.join(rates)} | {interval} |")
    lines += [
        "",
        "The scan's matched-size advantage in this replay is sensitive to how much of its"
        " discrete null mass is used. Its operational rate is close to the product's rate."
        " The new simulations of one contiguous run also agree with analytic power from"
        " weighting each possible miss total by its beta-binomial probability. Rankings"
        " depend on the alternatives and design. Operational differences also reflect the"
        " unequal attained sizes in the first table.",
        "",
        "Prospective false alarms and intervention value require a separate, preregistered"
        " operational study.",
        "",
        "[Rejection rates and Monte Carlo errors](r1_power.csv) ·"
        " [Paired differences and pointwise intervals](r1_paired.csv) ·"
        " [Exact attained sizes and machine-readable results](r1_study.json)",
        "",
        f"Run `uv run --locked python -B validation/r1_study.py` to regenerate"
        f" the artifacts, or add `--check` to compare them without writing.",
        "",
    ]
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="check generated files without writing")
    args = parser.parse_args()
    design = json.loads((HERE / "r1_design.json").read_text(encoding="utf-8"))
    reps = design["replicates_per_design_scenario"]
    alpha = Fraction(design["alpha"])
    words = check_run_tails()
    sizes, exact_power, power, paired = {}, {}, [], []
    for setting in design["designs"]:
        assert Fraction(setting["rank"], setting["n"] + 1) == Fraction(design["calibration_coverage"])
        rows, differences, exact_size, exact_cluster = simulate_design(setting, design["scenarios"], reps, alpha)
        sizes[setting["id"]] = exact_size
        exact_power[setting["id"]] = exact_cluster
        power.extend(rows)
        paired.extend(differences)
    reference_design = json.loads(
        (HERE / design["reference_replay"]["config"]).read_text(encoding="utf-8")
    )
    replay_power, replay_paired = replay_reference(reference_design)
    power.extend(replay_power)
    paired.extend(replay_paired)
    report = {
        "design_file": "r1_design.json",
        "short_words_checked": words,
        "null_sizes": exact_table(sizes),
        "pure_clustering_exact_power": exact_table(exact_power),
        "reference_replay": {"seed": reference_design["seed"], "power": replay_power,
                             "paired": replay_paired},
    }
    artifacts = {
        "r1_power.csv": csv_text(power),
        "r1_paired.csv": csv_text(paired),
        "r1_study.json": json.dumps(report, indent=2, allow_nan=False) + "\n",
        "r1_study.md": render_report(design, power, paired, sizes, words),
    }
    for name, content in artifacts.items():
        path = HERE / name
        if args.check:
            if path.read_text(encoding="utf-8") != content:
                parser.exit(1, f"Generated output differs: {name}\n")
        else:
            path.write_text(content, encoding="utf-8")
    print(f"R1 study: {len(design['designs'])} designs × {len(design['scenarios'])} scenarios,"
          f" {reps:,} trials each, plus the original {reference_design['replicates']:,}-trial replay."
          f" Longest-run tails checked against {words} words.")


if __name__ == "__main__":
    main()
