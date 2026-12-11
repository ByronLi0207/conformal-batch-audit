"""Size-matched power, calibration-conditional risk, and dependence stress."""

import csv
from fractions import Fraction
from functools import lru_cache
import json
from math import comb, sqrt
from pathlib import Path
import random

from conformal_batch_audit import AuditPlan, ExactAudit

HERE = Path(__file__).resolve().parent
METHODS = ("product", "min", "count", "scan")
ALL_METHODS = METHODS + ("iid",)
POP8 = tuple(bin(value).count("1") for value in range(256))


def write_rows(name: str, rows: list[dict]) -> None:
    with (HERE / name).open("w", newline="", encoding="utf-8") as file:
        writer = csv.DictWriter(file, fieldnames=list(rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def bit_pattern(scores: list[float], cutoff: float) -> int:
    return sum(1 << j for j, score in enumerate(scores) if score > cutoff)


def popcount(value: int) -> int:
    return sum(POP8[byte] for byte in value.to_bytes(max(1, (value.bit_length() + 7) // 8),
                                                    "little"))


class Decisions:
    def __init__(self, audit: ExactAudit, alpha: Fraction) -> None:
        self.audit = audit
        self.alpha = alpha
        m = audit.plan.batch_size
        self.window_lookups = tuple(
            (w, (1 << w) - 1, tuple(popcount(i) for i in range(1 << w)))
            for w in audit.plan.windows
        )
        self.cuts = {}
        for method in METHODS:
            if method == "scan":
                self.cuts[method] = tuple(audit.boundary(method, alpha, k) for k in range(m + 1))
                supports = [tuple(row.values()) for row in audit.scan_tails]
            else:
                boundary = audit.boundary(method, alpha)
                self.cuts[method] = (boundary,) * (m + 1)
                values = (audit.count_tails if method == "count" else
                          tuple(audit.joint_tails[method].values()))
                supports = [values] * (m + 1)
            for (cut, gamma), values in zip(self.cuts[method], supports):
                before = max((p for p in values if p < cut), default=Fraction(0))
                assert before + gamma * (cut - before) == alpha

    @lru_cache(maxsize=150000)
    def by_pattern(self, bits: int) -> tuple[tuple[float, ...], tuple[bool, ...]]:
        k = popcount(bits)
        maxima = tuple(
            max(lookup[(bits >> start) & mask] for start in range(self.audit.plan.batch_size - w + 1))
            for w, mask, lookup in self.window_lookups
        )
        return self.by_features(k, maxima)

    @lru_cache(maxsize=None)
    def by_features(
        self, k: int, maxima: tuple[int, ...],
    ) -> tuple[tuple[float, ...], tuple[bool, ...]]:
        # by_pattern derives every maximum from a single realizable word.
        values = self.audit._pvalues_for_attainable_maxima(k, maxima)
        boundary_chances = []
        for method in METHODS:
            cut, gamma = self.cuts[method][k]
            p_value = values[method]
            boundary_chances.append(1.0 if p_value < cut else
                                    float(gamma) if p_value == cut else 0.0)
        fixed = tuple(values[method] <= self.alpha for method in ALL_METHODS)
        return tuple(boundary_chances), fixed


class PairedResults:
    def __init__(self, methods: tuple[str, ...] = METHODS) -> None:
        self.methods = methods
        self.hits = [0] * len(methods)
        self.product_only = [0] * len(methods)
        self.reference_only = [0] * len(methods)

    def record(self, chances: tuple[float, ...], u: float) -> None:
        product_reject = u < chances[0]
        for j, chance in enumerate(chances):
            reject = u < chance
            self.hits[j] += reject
            self.product_only[j] += product_reject and not reject
            self.reference_only[j] += reject and not product_reject

    def summaries(
        self, design: dict, n: int, *, comparator: str = "baseline",
    ) -> tuple[list[dict], list[dict]]:
        power, deltas = [], []
        for j, method in enumerate(self.methods):
            rate = self.hits[j] / n
            power.append({**design, "method": method, "rejects": self.hits[j],
                          "rate": rate, "mcse": sqrt(rate * (1 - rate) / n)})
            if j:
                positive, negative = self.product_only[j], self.reference_only[j]
                delta = (positive - negative) / n
                assert self.hits[0] - self.hits[j] == positive - negative
                se = sqrt(max(0.0, (positive + negative) / n - delta * delta) / (n - 1))
                deltas.append({**design, comparator: method, "product_only": positive,
                               f"{comparator}_only": negative, "difference": delta, "mcse": se,
                               "mc_lower": delta - 1.96 * se, "mc_upper": delta + 1.96 * se})
        return power, deltas


def grid(
    design: dict, decide: Decisions,
) -> tuple[list[dict], list[dict], dict[str, int], list[dict]]:
    plan = decide.audit.plan
    m, n, q = plan.batch_size, plan.n_calibration, plan.rank
    widths, globals_, bursts = design["burst_widths"], design["global_shifts"], design["burst_shifts"]
    clusters = design["cluster_probabilities"]
    shift_keys = [(g, 0, 0.0) for g in globals_] + [
        (g, w, b) for g in globals_ for w in widths for b in bursts
    ]
    shift = {key: PairedResults() for key in shift_keys}
    ordinary = {key: PairedResults() for key in shift_keys if key[1]}
    cluster = {probability: PairedResults() for probability in clusters}
    rng = random.Random(design["seed"])
    reps = design["replicates"]
    for _ in range(reps):
        cutoff = rng.betavariate(q, n + 1 - q)
        scores = [rng.random() for _ in range(m)]
        u = rng.random()
        blocks = {w: ((1 << w) - 1) << rng.randrange(m - w + 1) for w in widths}
        base = {g: bit_pattern(scores, cutoff - g) for g in globals_}
        extra = {(g, b): bit_pattern(scores, cutoff - g - b) for g in globals_ for b in bursts}
        for (g, w, b), result in shift.items():
            bits = base[g] | (blocks[w] & extra[g, b]) if w else base[g]
            chances, fixed = decide.by_pattern(bits)
            result.record(chances, u)
            if w:
                # The ordinary indicators are exact zeros or ones.
                ordinary[g, w, b].record(fixed[:len(METHODS)], 0.5)

        null_bits = base[0.0]
        k = popcount(null_bits)
        centered = ((1 << k) - 1) << rng.randrange(m - k + 1)
        mix = rng.random()
        for probability, result in cluster.items():
            instance = centered if mix < probability else null_bits
            result.record(decide.by_pattern(instance)[0], u)
    null_results = shift[(0.0, 0, 0.0)]
    # The count decisions agree pathwise, because clustering holds K fixed.
    assert all(item.hits[2] == null_results.hits[2] for item in cluster.values())
    alpha = float(decide.alpha)
    for hits in null_results.hits:
        assert abs(hits / reps - alpha) < 5 * sqrt(alpha * (1 - alpha) / reps)

    power, difference = [], []
    for (g, w, b), item in shift.items():
        summary = {"scenario": "additive", "global_shift": g, "burst_width": w,
                   "burst_shift": b, "cluster_probability": ""}
        rows, pairs = item.summaries(summary, reps)
        power.extend(rows)
        difference.extend(pairs)
    for p, item in cluster.items():
        summary = {"scenario": "count-preserving", "global_shift": "", "burst_width": "",
                   "burst_shift": "", "cluster_probability": p}
        rows, pairs = item.summaries(summary, reps)
        power.extend(rows)
        difference.extend(pairs)
    candidates = [row for row in difference if row["baseline"] == "min" and row["burst_width"]]
    extremes = []
    for chosen in (max(candidates, key=lambda row: row["difference"]),
                   min(candidates, key=lambda row: row["difference"])):
        design_keys = ("scenario", "global_shift", "burst_width", "burst_shift", "cluster_probability")
        context = {key: chosen[key] for key in design_keys}
        key = (context["global_shift"], context["burst_width"], context["burst_shift"])
        rows, deltas = ordinary[key].summaries(context, reps)
        ordinary_delta = next(row for row in deltas if row["baseline"] == "min")
        extremes.append({
            "scenario": context,
            "matched_product_minus_minimum": {
                key: chosen[key] for key in ("difference", "mcse", "mc_lower", "mc_upper")
            },
            "ordinary_power": {row["method"]: row["rate"] for row in rows if row["method"] in ("product", "min")},
            "ordinary_product_minus_minimum": {
                key: ordinary_delta[key] for key in ("difference", "mcse", "mc_lower", "mc_upper")
            },
        })
    return power, difference, {"additive": len(shift), "count_preserving": len(cluster)}, extremes


def dependence(design: dict, decide: Decisions) -> list[dict]:
    plan = decide.audit.plan
    n, m = plan.n_calibration, plan.batch_size
    results = []
    for phi in design["stationary_ar1_phi"]:
        rng = random.Random(design["seed"] + 1)
        counts = [0] * len(ALL_METHODS)
        innovation = sqrt(1 - phi ** 2)
        for _ in range(design["replicates"]):
            value = rng.gauss(0.0, 1.0)
            scores = [abs(value)]
            for _ in range(n + m - 1):
                value = phi * value + innovation * rng.gauss(0.0, 1.0)
                scores.append(abs(value))
            cutoff = sorted(scores[:n])[plan.rank - 1]
            _, decisions = decide.by_pattern(bit_pattern(scores[n:], cutoff))
            for j, reject in enumerate(decisions):
                counts[j] += reject
        for method, hits in zip(ALL_METHODS, counts):
            rate = hits / design["replicates"]
            results.append({"phi": phi, "method": method, "rejects": hits, "rate": rate,
                            "mcse": sqrt(rate * (1 - rate) / design["replicates"])})
    return results


def conditional_risk(design: dict, audit: ExactAudit, alpha: Fraction) -> list[dict]:
    conditional = []
    for k, row in enumerate(audit.scan_tails):
        count, iid = audit.count_tails[k], audit.iid_tails[k]
        risks = dict.fromkeys(ALL_METHODS, Fraction(0))
        previous = Fraction(0)
        for scan in row.values():
            mass = scan - previous
            previous = scan
            pvalues = {"count": count, "scan": scan, "iid": iid,
                       "product": audit.joint_tails["product"][count * scan],
                       "min": audit.joint_tails["min"][min(count, scan)]}
            for method, value in pvalues.items():
                if value <= alpha:
                    risks[method] += mass
        assert previous == 1
        conditional.append(risks)
    output = []
    for method in ALL_METHODS:
        risk = [row[method] for row in conditional]
        assert sum(mass * r for mass, r in zip(audit.count_mass, risk)) == audit.null_size(method, alpha)
        m = audit.plan.batch_size
        for param in design["conditional_miss_probabilities"]:
            p = Fraction(str(param))
            total = sum(comb(m, k) * p ** k * (1 - p) ** (m-k) * risk[k]
                        for k in range(m + 1))
            output.append({"fixed_miss_probability": param, "method": method, "rate": float(total)})
    return output


def heatmap(design: dict, differences: list[dict]) -> None:
    cells = {(d["global_shift"], d["burst_width"], d["burst_shift"]): d for d in differences
             if d["baseline"] == "min" and d["scenario"] == "additive" and d["burst_width"]}
    ceiling = max(abs(row["difference"]) for row in cells.values())
    widths, shifts = design["burst_widths"], design["burst_shifts"]
    alpha = float(Fraction(design["plan"]["alpha"]))
    parts = [
        '<svg xmlns="http://www.w3.org/2000/svg" width="1140" height="550" viewBox="0 0 1140 550" '
        'role="img" aria-labelledby="title description">',
        '<title id="title">Where the product rule gains power</title>',
        '<desc id="description">Three heat maps show product minus minimum p-value power '
        'for different burst widths, strengths and background shifts at equal null size.</desc>',
        '<rect width="1140" height="550" rx="18" fill="#f5f3ed"/>',
        '<g font-family="system-ui, sans-serif" fill="#132927">',
        '<text x="42" y="60" font-size="33" font-weight="720">Product versus minimum p-value</text>',
        '<text x="42" y="92" font-size="18">Paired power difference in percentage points. '
        f'Both rules have exact randomized size {alpha:.0%}.</text>',
        '<text x="43" y="150" font-size="14" font-weight="680">BURST WIDTH</text>',
    ]
    for g_index, g in enumerate(design["global_shifts"]):
        x0 = 148 + g_index * 319
        parts.append(f'<text x="{x0}" y="146" font-size="18" font-weight="680">Background shift {g:.2f}</text>')
        for j, b in enumerate(shifts):
            parts.append(f'<text x="{x0+39+j*89}" y="180" font-size="15" '
                         f'text-anchor="middle">{b:.2f}</text>')
        for i, w in enumerate(widths):
            y = 193 + i * 64
            if g_index == 0:
                parts.append(f'<text x="101" y="{y+33}" font-size="17" text-anchor="end">{w}</text>')
            for j, b in enumerate(shifts):
                row = cells[g, w, b]
                delta = row["difference"]
                color = "#19766e" if delta >= 0 else "#b45334"
                opacity = 0.11 + 0.69 * abs(delta) / max(ceiling, 1e-9)
                label_color = "#ffffff" if opacity > 0.58 else "#132927"
                sign = "+" if delta >= 0 else "−"
                marker = " •" if row["mc_lower"] > 0 or row["mc_upper"] < 0 else ""
                x = x0 + 89 * j
                parts.append(f'<rect x="{x}" y="{y}" width="80" height="54" rx="5" '
                             f'fill="{color}" fill-opacity="{opacity:.3f}"/>')
                parts.append(f'<text x="{x+40}" y="{y+33}" text-anchor="middle" '
                             f'font-size="16" fill="{label_color}">{sign}{abs(delta)*100:.1f}{marker}</text>')
    parts.extend([
        '<text x="148" y="486" font-size="16">Columns show the additive burst shift. '
        'Green favors product and rust favors minimum.</text>',
        '<text x="148" y="515" font-size="16">• Pointwise 95% Monte Carlo interval excludes zero. '
        'Results refer to the simulated grid.</text>',
        '</g></svg>',
    ])
    (HERE / "power.svg").write_text("\n".join(parts) + "\n", encoding="utf-8")


def main() -> None:
    design = json.loads((HERE / "design.json").read_text(encoding="utf-8"))
    settings = design["plan"]
    plan = AuditPlan(settings["n_calibration"], settings["rank"], settings["batch_size"],
                     tuple(settings["windows"]))
    audit = ExactAudit(plan)
    alpha = Fraction(settings["alpha"])
    decide = Decisions(audit, alpha)
    power, paired, tally, extremes = grid(design, decide)
    write_rows("power.csv", power)
    write_rows("paired.csv", paired)
    heatmap(design, paired)
    serial = dependence(design, decide)
    write_rows("dependence.csv", serial)
    risks = conditional_risk(design, audit, alpha)
    write_rows("conditional.csv", risks)
    candidates = [d for d in paired if d["baseline"] == "min"]
    export = {
        "replicates_per_scenario": design["replicates"], "seed": design["seed"],
        "scenario_counts": {**tally, "stationary_dependence": len(design["stationary_ar1_phi"])},
        "matched_exact_size": float(alpha),
        "largest_product_gain_vs_min": max(candidates, key=lambda row: row["difference"]),
        "largest_product_loss_vs_min": min(candidates, key=lambda row: row["difference"]),
        "ordinary_power_at_matched_burst_extremes": extremes,
        "size_matched_null": [d for d in power if d["scenario"] == "additive" and
                              d["global_shift"] == 0 and d["burst_width"] == 0],
        "nonrandomized_dependence": serial, "conditional_size": risks,
    }
    (HERE / "study.json").write_text(json.dumps(export, indent=2, allow_nan=False) + "\n",
                                    encoding="utf-8")
    print(f"Study: {sum(export['scenario_counts'].values())} scenarios, "
          f"{design['replicates']:,} replicates each, exact matched boundaries verified.")


if __name__ == "__main__":
    main()
