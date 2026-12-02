"""Reproduce the routine and event-selected weather audits from a pinned snapshot."""

from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import math
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation
from fractions import Fraction
from itertools import product
from pathlib import Path
from typing import Iterable, Optional, Sequence
from urllib.request import Request, urlopen


HERE = Path(__file__).resolve().parent
DAY = timedelta(days=1)
SOURCE = "https://climate.weather.gc.ca/climate_data/bulk_data_e.html"
CATALOGUE = "https://open.canada.ca/data/en/dataset/5f963c2d-d4ed-5a79-8a31-c9c582ca5098"
LICENSE = "https://open.canada.ca/en/open-government-licence-canada"
FIELDS = ("date", "tmax_c", "tmax_flag")
DailyRows = dict[date, tuple[str, str]]


@dataclass(frozen=True)
class SeasonPlan:
    station_id: int
    fit_start: date
    fit_end: date
    calibration_start: date
    calibration_end: date
    audit_start: date
    audit_end: date
    calendar_anchor_year: int
    harmonics: int
    nominal_coverage: Fraction
    windows: tuple[int, ...]
    display_cutoff: Fraction
    tie_seed: Optional[int] = None  # Legacy plans used a replay seed for cutoff ties.
    event_source: Optional[str] = None

    @classmethod
    def read(cls, path: Path) -> SeasonPlan:
        fields = json.loads(path.read_text(encoding="utf-8"))
        for key in tuple(fields):
            if key.endswith(("_start", "_end")):
                fields[key] = date.fromisoformat(fields[key])
        fields["windows"] = tuple(fields["windows"])
        for key in ("display_cutoff", "nominal_coverage"):
            fields[key] = Fraction(fields[key])
        plan = cls(**fields)
        if not (
            plan.fit_start <= plan.fit_end < plan.calibration_start <= plan.calibration_end
            and plan.calibration_end + DAY == plan.audit_start <= plan.audit_end
        ):
            raise ValueError("Fit, calibration and contiguous audit dates must be chronological")
        return plan

    def dates(self, part: str) -> tuple[date, ...]:
        start = getattr(self, f"{part}_start")
        end = getattr(self, f"{part}_end")
        return tuple(start + i * DAY for i in range((end - start).days + 1))

    def source_urls(self) -> dict[int, str]:
        return {
            year: f"{SOURCE}?format=csv&stationID={self.station_id}&Year={year}&Month=1&Day=1&timeframe=2"
            for year in range(self.fit_start.year, self.audit_end.year + 1)
        }


@dataclass(frozen=True)
class AuditDay:
    day: date
    observed: Optional[float]
    forecast: float
    cutoff: float
    flag: str

    @property
    def lower(self) -> float:
        return self.forecast - self.cutoff

    @property
    def upper(self) -> float:
        return self.forecast + self.cutoff

    @property
    def score(self) -> Optional[float]:
        if self.observed is None:
            return None
        return abs(self.observed - self.forecast)

    @property
    def miss(self) -> Optional[int]:
        score = self.score
        return None if score is None else int(score > self.cutoff)


def canonical_temperature(text: str) -> str:
    if text.strip() == "":
        return ""
    try:
        temperature = Decimal(text.strip())
    except InvalidOperation as exc:
        raise ValueError(f"Invalid temperature {text!r}") from exc
    if not temperature.is_finite():
        raise ValueError(f"Invalid temperature {text!r}")
    return format(temperature.normalize(), "f")


def parse_source(content: str, year: int) -> DailyRows:
    """Read only calendar day, daily maximum temperature and its quality flag."""
    reader = csv.DictReader(io.StringIO(content.removeprefix("\ufeff")))
    date_column, value_column, flag_column = "Date/Time", "Max Temp (°C)", "Max Temp Flag"
    if reader.fieldnames is None or not {date_column, value_column, flag_column}.issubset(reader.fieldnames):
        raise ValueError(f"Expected climate daily columns for {year}")
    rows: DailyRows = {}
    for row in reader:
        day = date.fromisoformat(row[date_column])
        if day.year != year:
            raise ValueError(f"Date {day} is outside requested year {year}")
        if day in rows:
            raise ValueError(f"Duplicate source date {day}")
        rows[day] = canonical_temperature(row[value_column]), row[flag_column].strip()
    return rows


def canonical_snapshot(rows: DailyRows, dates: Iterable[date]) -> bytes:
    output = io.StringIO(newline="")
    writer = csv.writer(output, lineterminator="\n")
    writer.writerow(FIELDS)
    for day in dates:
        if day not in rows:
            raise ValueError(f"Source is missing calendar date {day}")
        writer.writerow((day.isoformat(), *rows[day]))
    return output.getvalue().encode("utf-8")


def fetch_snapshot(plan: SeasonPlan) -> bytes:
    rows: DailyRows = {}
    for year, url in plan.source_urls().items():
        request = Request(url, headers={"User-Agent": "conformal-batch-audit weather replay"})
        with urlopen(request, timeout=30) as response:
            rows.update(parse_source(response.read().decode("utf-8-sig"), year))
    days = plan.dates("fit") + plan.dates("calibration") + plan.dates("audit")
    return canonical_snapshot(rows, days)


def snapshot_rows(snapshot: bytes) -> DailyRows:
    reader = csv.DictReader(io.StringIO(snapshot.decode("utf-8")))
    if tuple(reader.fieldnames or ()) != FIELDS:
        raise ValueError("Unexpected weather snapshot schema")
    rows: DailyRows = {}
    for row in reader:
        day = date.fromisoformat(row["date"])
        if day in rows:
            raise ValueError(f"Duplicate snapshot date {day}")
        rows[day] = canonical_temperature(row["tmax_c"]), row["tmax_flag"]
    return rows


def basis(day: date, anchor_year: int, harmonics: int) -> tuple[float, ...]:
    start = date(anchor_year, 1, 1)
    period = (date(anchor_year + 1, 1, 1) - start).days
    phase = math.tau * (date(anchor_year, day.month, day.day) - start).days / period
    terms = [1.0]
    for harmonic in range(1, harmonics + 1):
        terms.extend((math.sin(harmonic * phase), math.cos(harmonic * phase)))
    return tuple(terms)


def fit_harmonics(rows: Sequence[tuple[date, float]], anchor_year: int, harmonics: int) -> tuple[float, ...]:
    """Solve the tiny normal equation with partial pivoting."""
    x = [basis(day, anchor_year, harmonics) for day, _ in rows]
    size = 1 + 2 * harmonics
    if len(x) < size:
        raise ValueError("Too few observed days to fit seasonal model")
    y = [value for _, value in rows]
    columns = list(zip(*x))
    matrix = [
        [math.fsum(a * b for a, b in zip(column, other)) for other in columns]
        + [math.fsum(a * b for a, b in zip(column, y))]
        for column in columns
    ]
    for j in range(size):
        pivot = max(range(j, size), key=lambda i: abs(matrix[i][j]))
        matrix[j], matrix[pivot] = matrix[pivot], matrix[j]
        scale = matrix[j][j]
        if abs(scale) <= 1e-12:
            raise ValueError("Seasonal harmonics are rank deficient")
        matrix[j] = [value / scale for value in matrix[j]]
        for i, row in enumerate(matrix):
            if i != j:
                factor = row[j]
                matrix[i] = [value - factor * term for value, term in zip(row, matrix[j])]
    return tuple(row[-1] for row in matrix)


def lag_one(rows: Sequence[tuple[date, float]]) -> tuple[Optional[float], int]:
    """Pearson correlation between observed one-calendar-day neighbors."""
    pairs = [(a, b) for (d, a), (e, b) in zip(rows, rows[1:]) if e - d == DAY]
    if len(pairs) < 2:
        return None, len(pairs)
    a, b = zip(*pairs)
    ma, mb = math.fsum(a) / len(a), math.fsum(b) / len(b)
    ca, cb = [x - ma for x in a], [x - mb for x in b]
    va, vb = math.fsum(x * x for x in ca), math.fsum(x * x for x in cb)
    correlation = math.fsum(x * y for x, y in zip(ca, cb)) / math.sqrt(va * vb) if va and vb else None
    return correlation, len(pairs)


def coverage_rank(n: int, target: Fraction) -> int:
    rank = math.ceil((n + 1) * target)
    if not 1 <= rank <= n:
        raise ValueError("Too few observed calibration scores for the prescribed nominal coverage")
    return rank


def complete_words(bins: Sequence[Optional[int]]) -> Iterable[tuple[int, ...]]:
    """Enumerate the two values of each unresolved miss indicator, preserving dates."""
    missing = sum(bit is None for bit in bins)
    if missing > 10:
        raise ValueError("Weather replay has too many unknowns to enumerate all completions")
    for completion in product((0, 1), repeat=missing):
        replacements = iter(completion)
        yield tuple(next(replacements) if bit is None else bit for bit in bins)


def replay(plan: SeasonPlan, snapshot: bytes, digest: str) -> tuple[dict, list[AuditDay]]:
    from conformal_batch_audit import AuditPlan, ExactAudit
    from conformal_batch_audit.closed import _closed_fusion_bounds

    rows = snapshot_rows(snapshot)
    dates = {part: plan.dates(part) for part in ("fit", "calibration", "audit")}
    splits = {}
    for part, days in dates.items():
        if any(day not in rows for day in days):
            raise ValueError(f"Snapshot is missing a calendar row in the fixed {part} period")
        splits[part] = [(day, float(rows[day][0])) for day in days if rows[day][0]]

    coefficients = fit_harmonics(splits["fit"], plan.calendar_anchor_year, plan.harmonics)

    def prediction(day: date) -> float:
        x = basis(day, plan.calendar_anchor_year, plan.harmonics)
        return math.fsum(a * b for a, b in zip(x, coefficients))

    residuals = {
        name: [(day, value - prediction(day)) for day, value in samples]
        for name, samples in splits.items()
    }
    calibration_scores = [abs(value) for _, value in residuals["calibration"]]
    n, m = len(calibration_scores), len(dates["audit"])
    rank = coverage_rank(n, plan.nominal_coverage)
    observed = dict(splits["audit"])
    if not observed:
        raise ValueError("The fixed audit period has no observed temperatures")
    cutoff = sorted(calibration_scores)[rank - 1]
    auditor = ExactAudit(AuditPlan(n, rank, m, plan.windows))
    alpha = plan.display_cutoff
    day_rows = [AuditDay(day, observed.get(day), prediction(day), cutoff, rows[day][1])
                for day in dates["audit"]]
    labels = [row.miss for row in day_rows]
    misses = labels.count(1)
    tied = [i for i, row in enumerate(day_rows) if row.score == cutoff]
    words = list(complete_words(labels))
    completions = [auditor.evaluate(word) for word in words]
    p_values = {
        method: [getattr(result, f"p_{method}") for result in completions]
        for method in ("count", "scan", "product", "min", "iid")
    }
    if tied:
        closed = [_closed_fusion_bounds(auditor, word, tied, methods=("product", "min"))
                  for word in words]
        p_values.update({method: [result[method] for result in closed] for method in ("product", "min")})
    count_bounds = [min(c.miss_count for c in completions), max(c.miss_count for c in completions)]
    p_ranges = {method: (min(values), max(values)) for method, values in p_values.items()}
    p_min, p_max = p_ranges["product"]
    cutoffs = "all" if p_max <= alpha else "none" if p_min > alpha else "some"
    inspect_index = min(range(len(words)), key=p_values["product"].__getitem__)
    inspect_word, inspect_result = words[inspect_index], completions[inspect_index]
    has_window = inspect_result.p_scan < 1

    def window_details(window: tuple[int, int, int]) -> dict:
        first, last, misses = window
        return {
            "start_position": first,
            "end_position": last,
            "start_date": str(day_rows[first - 1].day),
            "end_date": str(day_rows[last - 1].day),
            "misses": misses,
        }

    correlations = {}
    for part, daily in residuals.items():
        signed, count = lag_one(daily)
        absolute, _ = lag_one([(d, abs(v)) for d, v in daily])
        correlations[part] = {
            "adjacent_pairs": count,
            "signed_residual": None if signed is None else round(signed, 12),
            "absolute_residual": None if absolute is None else round(absolute, 12),
        }
    summary = {
        "design": {
            "station_id": plan.station_id,
            "fit_dates": [str(plan.fit_start), str(plan.fit_end)],
            "calibration_dates": [str(plan.calibration_start), str(plan.calibration_end)],
            "audit_dates": [str(plan.audit_start), str(plan.audit_end)],
            "n_calibration": n,
            "calibration_days_without_tmax": len(dates["calibration"]) - n,
            "batch_size": m,
            "rank": rank,
            "target_marginal_coverage": float(plan.nominal_coverage),
            "minimum_marginal_coverage_under_exchangeability": float(Fraction(rank, n + 1)),
            "windows": list(plan.windows),
            "display_cutoff": float(alpha),
            "endpoint_policy": "closed",
        },
        "provenance": {"catalogue": CATALOGUE, "license": LICENSE, "snapshot_sha256": digest},
        "fit": {
            "training_days_used": len(splits["fit"]),
            "training_days_without_tmax": len(dates["fit"]) - len(splits["fit"]),
            "harmonics": plan.harmonics,
            "coefficients_intercept_sin_cos": [round(value, 12) for value in coefficients],
            "lag_one_correlations": correlations,
        },
        "audit": {
            "observed_days": len(observed),
            "unknown_dates": [str(row.day) for row in day_rows if row.miss is None],
            "miss_count": misses,
            "coverage": (len(observed) - misses) / len(observed),
            "miss_count_range": count_bounds,
            "coverage_range_all_dates": [float(Fraction(m - k, m)) for k in reversed(count_bounds)],
            "half_width_c": round(cutoff, 12),
            "threshold_ties_in_audit": len(tied),
            "completion_count": len(completions),
            "p_value_ranges": {name: list(map(float, values)) for name, values in p_ranges.items()},
            "exact_p_value_ranges": {name: list(map(str, values)) for name, values in p_ranges.items()},
            "product_cutoff_status": cutoffs,
            "strongest_window": window_details(inspect_result.window) if has_window else None,
            "strongest_window_completion": {
                str(row.day): bit for bit, row in zip(inspect_word, day_rows) if has_window and row.miss is None
            },
            "possible_strongest_windows": [
                window_details(window) for window in sorted({c.window for c in completions if c.p_scan < 1})
            ],
        },
    }
    if plan.event_source:
        summary["design"]["batch_selection"] = {
            "type": "retrospective_event_selected",
            "anchor_date": str(plan.audit_start),
            "source_url": plan.event_source,
            "interpretation": "Descriptive only because the known event selected the batch and daily scores can be dependent.",
        }
    return summary, day_rows

def render_csv(rows: Sequence[AuditDay]) -> str:
    output = io.StringIO(newline="")
    writer = csv.writer(output, lineterminator="\n")
    writer.writerow(("date", "observed_c", "seasonal_forecast_c", "lower_c", "upper_c", "status", "tmax_flag"))
    for row in rows:
        numeric = (row.observed, row.forecast, row.lower, row.upper)
        values = tuple(f"{v:.6f}" if v is not None else "" for v in numeric)
        status = "unknown" if row.miss is None else "miss" if row.miss else "covered"
        writer.writerow((row.day.isoformat(), *values, status, row.flag))
    return output.getvalue()


def render_plot(summary: dict, rows: Sequence[AuditDay]) -> str:
    width, height = 1080, 480
    left, right, top, bottom = 80, 1024, 118, 378
    lo = 5 * math.floor(min(min(row.lower, row.observed if row.observed is not None else row.lower) for row in rows) / 5)
    hi = 5 * math.ceil(max(max(row.upper, row.observed if row.observed is not None else row.upper) for row in rows) / 5)
    lo, hi = (lo - 1, hi + 1) if lo == hi else (lo, hi)
    step = (right - left) / len(rows)

    def x(i: int) -> float:
        return left + (i + 0.5) * step

    def y(value: float) -> float:
        return bottom - (value - lo) * (bottom - top) / (hi - lo)

    def points(field: str, indices: Iterable[int]) -> str:
        return " ".join(f"{x(i):.2f},{y(getattr(rows[i], field)):.2f}" for i in indices)

    audit = summary["audit"]
    window = audit["strongest_window"]
    is_event = "batch_selection" in summary["design"]
    pill = "Strongest exploratory window" if is_event and not audit["unknown_dates"] else "Window in the smallest-p completion"
    eyebrow = "EVENT-SELECTED WEATHER REPLAY" if is_event else "PUBLIC WEATHER REPLAY"
    event_year = summary["design"]["audit_dates"][0][:4]
    title = f"A frozen interval during the {event_year} extreme-heat event" if is_event else "A fixed seasonal interval across one audit batch"
    footer = ("Event-selected and chronological. Interpret the p-values descriptively."
              if is_event else "Source observations and licence in weather_data.md. Chronological p-values are descriptive.")
    desc = "Daily observed maximum temperature, a seasonal baseline, its calibrated interval"
    desc += ", and the strongest exploratory window." if window else "."
    content = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}" role="img" aria-labelledby="title desc">',
        f'<title id="title">{title if is_event else "One fixed chronological temperature audit"}</title>',
        f'<desc id="desc">{desc} Daily dependence makes p-values descriptive.</desc>',
        '<rect width="1080" height="480" rx="14" fill="#f7f8f4"/>',
        '<g font-family="system-ui, sans-serif" fill="#152f31">',
        f'<text x="52" y="43" font-size="15" font-weight="700" letter-spacing="1.4" fill="#315e61">{eyebrow}</text>',
        f'<text x="52" y="79" font-size="29" font-weight="700">{title}</text>',
        f'<text x="{left}" y="105" font-size="13">Daily maximum temperature (°C)</text>',
    ]
    if window:
        start, end = window["start_position"], window["end_position"]
        content.append(
            f'<rect x="{left + (start - 1) * step:.2f}" y="{top}" '
            f'width="{(end - start + 1) * step:.2f}" height="{bottom - top}" fill="#faebd9"/>'
        )
    for tick in range(lo, hi + 1, 5):
        yp = y(tick)
        content.extend((
            f'<line x1="{left}" x2="{right}" y1="{yp:.2f}" y2="{yp:.2f}" stroke="#d4e0dd"/>',
            f'<text x="{left - 13}" y="{yp + 4:.2f}" font-size="12" text-anchor="end">{tick}</text>',
        ))
    forward = range(len(rows))
    reverse = range(len(rows) - 1, -1, -1)
    content.extend((
        f'<polygon points="{points("upper", forward)} {points("lower", reverse)}" fill="#afceca" fill-opacity=".62"/>',
        f'<polyline points="{points("forecast", forward)}" fill="none" stroke="#408985" stroke-dasharray="6 5" stroke-width="1.7"/>',
    ))
    for i, row in enumerate(rows):
        if row.observed is None:
            content.append(f'<circle cx="{x(i):.2f}" cy="{bottom + 7}" r="3" fill="none" stroke="#6f6460"/>')
            continue
        if i and rows[i - 1].observed is not None:
            content.append(
                f'<line x1="{x(i - 1):.2f}" y1="{y(rows[i - 1].observed):.2f}" '
                f'x2="{x(i):.2f}" y2="{y(row.observed):.2f}" stroke="#18484c" stroke-width="2.3"/>'
            )
        color, radius = ("#ab4e27", 5) if row.miss else ("#18484c", 2.8)
        content.append(f'<circle cx="{x(i):.2f}" cy="{y(row.observed):.2f}" r="{radius}" fill="{color}"/>')
    for i in sorted({0, *(len(rows) * j // 4 - 1 for j in range(1, 5) if len(rows) * j >= 4)}):
        content.append(f'<text x="{x(i):.2f}" y="{bottom + 23}" font-size="12" text-anchor="middle">{rows[i].day.isoformat()[5:]}</text>')
    content.extend((
        '<circle cx="86" cy="427" r="4" fill="#18484c"/><text x="98" y="432" font-size="13">Observed</text>',
        '<rect x="184" y="421" width="19" height="12" rx="2" fill="#afceca"/><text x="213" y="432" font-size="13">Seasonal forecast interval</text>',
        '<circle cx="417" cy="427" r="5" fill="#ab4e27"/><text x="429" y="432" font-size="13">Miss</text>',
    ))
    if window:
        content.append(f'<rect x="498" y="421" width="19" height="12" rx="2" fill="#faebd9" stroke="#d4b18e"/><text x="527" y="432" font-size="13">{pill}</text>')
    content.extend((
        '<circle cx="865" cy="427" r="4" fill="none" stroke="#6f6460"/><text x="877" y="432" font-size="13">Unknown</text>',
        f'<text x="80" y="458" font-size="12" fill="#496667">{footer}</text>',
        '</g></svg>',
    ))
    return "\n".join(content) + "\n"


def formatted(value: Optional[float], format_spec: str) -> str:
    return "—" if value is None else format(value, format_spec)


def render_report(summary: dict, rows: Sequence[AuditDay]) -> str:
    design, fit, audit = (summary[key] for key in ("design", "fit", "audit"))
    stats = audit["p_value_ranges"]
    window = audit["strongest_window"]
    dates = {part: " through ".join(design[f"{part}_dates"]) for part in ("fit", "calibration", "audit")}
    assignments = ", ".join(f"{date} as {'a miss' if bit else 'covered'}" for date, bit in audit["strongest_window_completion"].items())
    cutoffs = audit["product_cutoff_status"]
    selection = design.get("batch_selection")
    stem = "weather_event" if selection else "weather"
    title = "An event-selected extreme-heat replay" if selection else "A single chronological weather audit"
    opening = (
        f"An [official review of the extreme-heat event]({selection['source_url']}) anchors the first audit date at {selection['anchor_date']}. "
        "The known event motivated this retrospective batch, and the calendar and windows were specified before replaying its station observations. "
        "The example illustrates the output an analyst would inspect. Event selection and daily dependence make the p-values descriptive."
        if selection else
        "This retrospective handoff emulates an analyst reviewing one frozen seasonal prediction rule on the last date of a planned batch. "
        "The rule predicts daily maximum temperature from calendar day alone. Its absolute-error cutoff is held fixed across the batch."
    )
    if audit["unknown_dates"]:
        coverage_note = (
            f"The label is unknown on {', '.join(audit['unknown_dates'])}. Across all {audit['completion_count']} assignments, "
            f"coverage over all {design['batch_size']} dates lies between {audit['coverage_range_all_dates'][0]:.1%} and {audit['coverage_range_all_dates'][1]:.1%}. "
            f"The product p-value crosses the predeclared {design['display_cutoff']:.0%} display cutoff for {cutoffs} of the compatible completions."
        )
    else:
        decision = "crosses" if cutoffs == "all" else "stays above"
        coverage_note = (
            f"All {design['batch_size']} audit outcomes are observed. "
            f"The calibrated product p-value {decision} the {design['display_cutoff']:.0%} display cutoff."
        )
    window_note = "The selected completion has a scan p-value of 1. "
    if window and audit["unknown_dates"]:
        window_note = (
            f"The plot highlights {window['start_date']} through {window['end_date']}, the strongest window in the completion with the smallest product p-value. "
            f"That completion treats {assignments}. "
            f"The completions yield {len(audit['possible_strongest_windows'])} distinct strongest-window positions or miss counts. "
        )
    elif window:
        window_note = f"The plot highlights {window['start_date']} through {window['end_date']}, the strongest exploratory window. "
    elif not audit["unknown_dates"]:
        window_note = "The scan p-value is 1. "
    inspect_scope = "highlighted" if window else "audit"
    recommendation = {
        "all": f"The crossing is insensitive to the missing labels. Inspect the {inspect_scope} dates, source flags and signed errors before making an operational decision.",
        "some": f"Resolve the missing source observations before declaring a crossing. Inspect the {inspect_scope} dates and any nearby source flags.",
        "none": "Every compatible completion stays above the display cutoff. Log the missing source days, check the quality flags, and inspect whether the largest signed residuals tend to run in the same direction before the handoff.",
    }[cutoffs]
    if not audit["unknown_dates"] and cutoffs == "all":
        recommendation = (
            f"Compare the {inspect_scope} observations with the recorded quality flags and nearby independent records. "
            "Review the model inputs and the consistently signed residuals before deciding whether an updated forecast is needed."
        )
    if window:
        recommendation += " The highlighted window directs inspection and does not establish a change point."
    result_header = "Observed audit and missing-outcome sensitivity" if audit["unknown_dates"] else "Observed audit"
    p_header = ("| Method | Minimum p | Maximum p |", "| --- | ---: | ---: |") if audit["unknown_dates"] else (
        "| Method | p-value |", "| --- | ---: |"
    )
    outcome_note = (
        "All audit dates retain their positions. Each missing outcome is assigned both possible miss indicators in a sensitivity calculation."
        if audit["unknown_dates"] else
        "Each date retains its chronological position for the window scan."
    )
    plot_alt = "Observed daily temperatures and their seasonal forecast interval"
    if window:
        plot_alt = "Observed daily temperatures, their seasonal forecast interval and the highlighted exploratory window"
    text = [
        f"# {title}",
        "",
        f"![{plot_alt}]({stem}.svg)",
        "",
        opening,
        "",
        "## Protocol and source",
        "",
        f"Read maximum daily temperature at station `{design['station_id']}`. Fit the seasonal regression on {dates['fit']}, "
        f"calibrate on {dates['calibration']} and audit the next {design['batch_size']} calendar days over {dates['audit']}. "
        f"The two prespecified window widths are {' and '.join(map(str, design['windows']))} calendar days. The [replay plan]({stem}_plan.json) records these choices.",
        "",
        f"Ordinary least squares fits an intercept and {fit['harmonics']} sine/cosine pairs, with month and day mapped to a common leap calendar. "
        f"The fit uses {fit['training_days_used']:,} observed days. {fit['training_days_without_tmax']:,} fit dates and {design['calibration_days_without_tmax']} calibration dates lack a temperature. "
        "The dates and windows stay fixed. Fit and calibration use the available observations. "
        f"The predeclared coverage target $c$ is {design['target_marginal_coverage']:.0%}, with rank $k = \\lceil c(n + 1) \\rceil$ for $n$ available calibration values. "
        f"Rank {design['rank']} among {design['n_calibration']} values gives a symmetric half-width of {audit['half_width_c']:.3f} °C. "
        f"Closed endpoints count as covered. This replay has {audit['threshold_ties_in_audit']} endpoint observations. "
        "Misses and ties compare the absolute residual with the same cutoff used in calibration. "
        "Reported interval coordinates are for display. "
        "When endpoint ties occur, the product and minimum entries use conservative upper bounds over tie completions. "
        + outcome_note,
        "",
        "The [weather data provenance](weather_data.md) records sources, attribution, normalization and refresh instructions.",
        "",
        f"## {result_header}",
        "",
        f"The fixed rule misses {audit['miss_count']} of {audit['observed_days']} observed dates ({audit['coverage']:.1%} coverage). "
        + coverage_note,
        "",
        *p_header,
    ]
    methods = {
        "product": "Calibrated product", "min": "Calibrated minimum", "count": "Count", "scan": "Conditional scan", "iid": "Independent-binomial reference"
    }
    if audit["threshold_ties_in_audit"]:
        methods["product"] = "Closed-endpoint product upper bound"
        methods["min"] = "Closed-endpoint minimum upper bound"
    for name, label in methods.items():
        low, high = stats[name]
        p_row = f"| {label} | {low:.6g} |"
        text.append(f"{p_row} {high:.6g} |" if audit["unknown_dates"] else p_row)
    text.extend((
        "",
        window_note + f"The [full daily replay]({stem}_replay.csv) retains all labels, source flags and higher precision.",
    ))
    if window:
        text.extend((
            "",
            "| Audit date | Observed max (°C) | Seasonal forecast (°C) | Interval (°C) | Miss | Source flag |",
            "| --- | ---: | ---: | --- | --- | --- |",
        ))
        for row in rows[window["start_position"] - 1:window["end_position"]]:
            miss = "Unknown" if row.miss is None else "Yes" if row.miss else "No"
            text.append(
                f"| {row.day} | {formatted(row.observed, '.1f')} | {row.forecast:.2f} | {row.lower:.2f} to {row.upper:.2f} | {miss} | {row.flag or '—'} |"
            )
    text.extend((
        "", f"**Follow-up.** {recommendation}",
        "", "## What the p-values mean here", "",
        "Pearson lag-one correlations use only adjacent calendar days with both temperatures observed.",
        "", "| Split | Pairs | Signed residual | Absolute residual |", "| --- | ---: | ---: | ---: |",
    ))
    for part, entry in fit["lag_one_correlations"].items():
        text.append(f"| {part.capitalize()} | {entry['adjacent_pairs']:,} | {formatted(entry['signed_residual'], '.3f')} | {formatted(entry['absolute_residual'], '.3f')} |")
    text.extend((
        "",
        "Chronological residuals can remain dependent after adjustment. Treat the weather p-values as descriptive reference values. "
        "Formal false-alarm control applies to one predeclared audit under joint exchangeability of calibration and audit scores, averaged over repeated calibration and audit draws. "
        + ("The cutoff crossing in this selected case does not estimate a false-alarm rate or validate a time-series detection procedure."
           if selection else "The realized cutoff, seasonal dependence and observation gaps are fixed features of this illustrated handoff."),
        "",
        f"[Machine-readable summary and exact ranges]({stem}_summary.json)",
    ))
    return "\n".join(text) + "\n"

def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fetch", action="store_true", help="re-fetch official annual CSVs and verify the pinned normalized snapshot")
    args = parser.parse_args()
    plan = SeasonPlan.read(HERE / "weather_plan.json")
    manifest = json.loads((HERE / "weather_manifest.json").read_text(encoding="utf-8"))
    snapshot = fetch_snapshot(plan) if args.fetch else (HERE / "weather_snapshot.csv").read_bytes()
    digest = hashlib.sha256(snapshot).hexdigest()
    if digest != manifest["sha256"] or len(snapshot) != manifest["bytes"]:
        parser.exit(1, f"Weather snapshot differs from the pinned release (SHA-256 {digest}).\n")
    cases = (
        ("weather", "Weather audit", plan),
        ("weather_event", "Extreme-heat replay", SeasonPlan.read(HERE / "weather_event_plan.json")),
    )
    case_results = [(stem, label, *replay(case_plan, snapshot, digest)) for stem, label, case_plan in cases]
    print(f"Weather snapshot verified (SHA-256 {digest})")
    for stem, label, summary, rows in case_results:
        outputs = {
            f"{stem}_summary.json": json.dumps(summary, indent=2, allow_nan=False) + "\n",
            f"{stem}_replay.csv": render_csv(rows),
            f"{stem}.svg": render_plot(summary, rows),
            f"{stem}.md": render_report(summary, rows),
        }
        for name, content in outputs.items():
            with (HERE / name).open("w", encoding="utf-8", newline="\n") as stream:
                stream.write(content)
        audit = summary["audit"]
        low, high = audit["p_value_ranges"]["product"]
        print(f"{label}: {audit['miss_count']}/{audit['observed_days']} observed misses, product p in [{low:.6g}, {high:.6g}] (descriptive)")


if __name__ == "__main__":
    main()
