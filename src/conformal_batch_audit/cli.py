"""Command line for auditing one batch of split-conformal predictions."""

import argparse
import csv
from decimal import Context, Decimal, DecimalException, Inexact, InvalidOperation, MAX_EMAX, MIN_EMIN, Overflow
from fractions import Fraction
from hashlib import sha256
from io import StringIO
import json
import math
import os
from pathlib import Path
import re
from stat import S_IMODE
import sys
from tempfile import NamedTemporaryFile
from typing import Iterator, NamedTuple, Optional, Sequence, TextIO, Union, cast

from . import AuditPlan, ExactAudit, score_batch, score_closed_batch
from ._rational import encode_rational
from .core import Score, preflight_plan


InputScore = Union[Decimal, Score]
InputDigests = dict[str, str]
_ASCII_DECIMAL = re.compile(r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?")
_GROUPED_DECIMAL = re.compile(r"[+-]?[1-9][0-9]{0,2}(?:,[0-9]{3})+(?:\.[0-9]*)?(?:[eE][+-]?[0-9]+)?")
_IntervalColumns = tuple[str, str, str]
_INTERVAL_COLUMNS = ("y", "lower", "upper")
_INTERVAL_COLUMN_ROLES = ("actual", "lower", "upper")
_INTERVAL_COLUMN_OPTIONS = ("--actual-column", "--lower-column", "--upper-column")
_INTERVAL_PRECISION = 1000
_MISS_COLUMNS = ("row_number", "missed")
_INTERVAL_MISS_COLUMNS = (*_MISS_COLUMNS, "calibrated_lower", "calibrated_upper")
_ID_COLUMNS = ("timestamp", "time", "id")
_CSV_FIELD_PADDING = {
    delimiter: re.compile(rf'(?: *"(?:[^"]|"")*"|( *)[^{delimiter}\r\n]*)(?:{delimiter}|\r\n|\r|\n|\Z)')
    for delimiter in (",", ";")
}
_DECIMAL_RATIO = re.compile(r"[+-]?[0-9]+\s*/\s*[0-9]+")
_HEX_RATIO = re.compile(r"[+-]?0[xX][0-9a-fA-F]+\s*/\s*0[xX][0-9a-fA-F]+")
_SHA256 = re.compile(r"[0-9a-f]{64}")
_ANALYSIS_MODES = ("randomized", "closed")
_ALARM_RULES = ("product", "count")
_INPUT_FORMATS = ("score", "intervals")
_WINDOW_HELP = "comma-separated window lengths (default: 4 and 7, shortened for small batches)"


class _AnalysisSettings(NamedTuple):
    analysis_mode: str
    alarm_rule: str
    input_format: str = "score"
    coverage: Optional[str] = None
    interval_columns: Optional[_IntervalColumns] = None


class _BatchRecord(NamedTuple):
    location: str
    fields: list[str]
    values: tuple[Decimal, ...]


class _BatchRecords:
    def __init__(self, id_column: Optional[str], export: bool, *, json_output: bool = False):
        self.id_column = id_column
        self.export = export
        self.preserve_padding = export or (json_output and id_column is not None)
        self.header_line = 1
        self.header: list[str] = []
        self.rows: list[_BatchRecord] = []
        self.interval_distances: Optional[list[tuple[Decimal, Decimal]]] = None if json_output else []
        self.ids: list[str] = []
        self.id_index: Optional[int] = None
        self.id_label = ""

    def set_header(self, path: Path, line: int, fields: list[str], header: list[str]) -> None:
        self.header_line = line
        self.header = fields
        if self.id_column is None:
            for name in _ID_COLUMNS:
                if name in header:
                    self.id_index = header.index(name)
                    self.id_label = name
                    break
            return

        name = self.id_column.strip().casefold()
        location = f"{path}: line {line}, column {name!r}"
        if not name or name not in header:
            raise ValueError(f"{location}: ID column not found; use a column from the batch header")
        self.id_index = header.index(name)
        self.id_label = fields[self.id_index].strip()

    def add_row(self, location: str, fields: list[str], values: tuple[Decimal, ...]) -> None:
        if self.id_index is not None:
            identifier = fields[self.id_index]
            if self.id_column is not None and not identifier.strip():
                name = self.id_column.strip().casefold()
                raise ValueError(f"{location}, column {name!r}: missing ID; enter a record identifier")
            self.ids.append(identifier)
        if self.export:
            self.rows.append(_BatchRecord(location, fields, values))


def parse_alpha(value: str) -> Fraction:
    if not isinstance(value, str):
        raise ValueError("alpha must be a decimal or rational string")
    literal = value.strip()
    try:
        if _HEX_RATIO.fullmatch(literal):
            numerator, denominator = literal.split("/")
            alpha = Fraction(int(numerator, 16), int(denominator, 16))
        elif _DECIMAL_RATIO.fullmatch(literal):
            numerator, denominator = literal.split("/")
            alpha = Fraction(int(Decimal(numerator)), int(Decimal(denominator)))
        elif _ASCII_DECIMAL.fullmatch(literal):
            alpha = Fraction(Decimal(literal))
        else:
            alpha = Fraction(literal)
    except (InvalidOperation, ValueError, ZeroDivisionError) as error:
        raise ValueError("alpha must be a decimal or rational string") from error
    if not 0 < alpha < 1:
        raise ValueError("alpha must be strictly between zero and one")
    return alpha


def _csv_rows(
    path: Path, file: TextIO, *, preserve_padding: bool = False, delimiter: str = ",",
) -> Iterator[tuple[int, list[str], list[str]]]:
    physical_line = ""
    record_lines: list[str] = []

    def track_lines() -> Iterator[str]:
        nonlocal physical_line
        for physical_line in file:
            if preserve_padding:
                record_lines.append(physical_line)
            yield physical_line

    reader = csv.reader(track_lines(), delimiter=delimiter, strict=True, skipinitialspace=True)
    while True:
        line = reader.line_num + 1
        record_lines.clear()
        try:
            row = next(reader)
        except StopIteration:
            return
        except csv.Error as error:
            raise ValueError(f"{path}: line {line}: invalid CSV ({error}); check the quoting and separators") from error
        # An empty quoted cell is a field. Only skip blank physical lines.
        if row and (reader.line_num != line or physical_line.strip()):
            original = row
            if preserve_padding:
                # Restore spaces on unquoted fields for output. The reader
                # also accepts spaces before a quoted field as CSV syntax.
                padding = _CSV_FIELD_PADDING[delimiter].finditer("".join(record_lines))
                original = [(match[1] or "") + field for field, match in zip(row, padding)]
            yield line, row, original


def _csv_decimal(literal: str, location: str, *, decimal_comma: bool = False) -> Decimal:
    literal = literal.strip()
    if not literal:
        raise ValueError(f"{location}: missing value. To rerun, enter a finite decimal from the source data.")
    if decimal_comma:
        normalized = literal.replace(",", ".")
        if "." in literal or not _ASCII_DECIMAL.fullmatch(normalized):
            raise ValueError(f"{location}: invalid decimal-comma value {literal!r}. "
                             "Use a comma as the decimal point and omit thousands separators.")
        literal = normalized
    elif "," in literal:
        if not _GROUPED_DECIMAL.fullmatch(literal):
            raise ValueError(f"{location}: invalid thousands grouping {literal!r}. Use one to three digits "
                             "without a leading zero before the first comma and three digits after each comma. "
                             "Use '.' as the decimal point.")
        literal = literal.replace(",", "")
    if _ASCII_DECIMAL.fullmatch(literal):
        try:
            value = Decimal(literal)
            if value.is_finite():
                return value
        except InvalidOperation:
            pass
    raise ValueError(f"{location}: expected a finite decimal such as 12.5")


def _csv_values(
    path: Path, file: TextIO, columns: tuple[str, ...], *,
    records: Optional[_BatchRecords] = None,
    text_columns: tuple[str, ...] = (),
    missing_columns_hint: str = "",
    allow_empty: bool = False,
    decimal_comma_csv: bool = False,
) -> Iterator[tuple[str, tuple[Decimal, ...]]]:
    rows = _csv_rows(path, file, preserve_padding=records is not None and records.preserve_padding,
                     delimiter=";" if decimal_comma_csv else ",")
    header_line, fields, original = next(rows, (1, [], []))
    header = [field.strip().casefold() for field in fields]
    data_width = len(header)
    while data_width and not header[data_width - 1]:
        data_width -= 1
    # A single unnamed column was already allowed and may contain data.
    if len(header) - data_width < 2:
        data_width = len(header)
    positions: dict[str, int] = {}
    for index, name in enumerate(header[:data_width]):
        if name in positions:
            raise ValueError(f"{path}: line {header_line}, column {name!r}: duplicate header in "
                             f"columns {positions[name] + 1} and {index + 1}; rename or remove one column")
        positions[name] = index
    missing = [name for name in dict.fromkeys((*columns, *text_columns)) if name not in positions]
    if missing:
        label = "column" if len(missing) == 1 else "columns"
        names = ", ".join(map(repr, missing))
        raise ValueError(f"{path}: line {header_line}, {label} {names}: missing required {label}. "
                         f"Rename or add the missing {label} in the CSV header.{missing_columns_hint}")
    if records is not None:
        records.set_header(path, header_line, original[:data_width], header[:data_width])

    line = header_line
    for line, row, original in rows:
        location = f"{path}: line {line}"
        if len(row) < len(header):
            name = header[len(row)]
            column = repr(name) if name else str(len(row) + 1)
            raise ValueError(f"{location}, column {column}: missing field; add a cell for this column")
        if len(row) > len(header):
            separator = "semicolons" if decimal_comma_csv else "commas"
            raise ValueError(f"{location}, column {len(header) + 1}: extra field; quote values with {separator}")
        for index in range(data_width, len(header)):
            if row[index].strip():
                raise ValueError(f"{location}, column {index + 1}: data under a blank trailing header. "
                                 "Give this column a name or remove it if it is unnecessary.")
        values = tuple(_csv_decimal(row[positions[name]], f"{location}, column {name!r}",
                                    decimal_comma=decimal_comma_csv)
                       for name in columns)
        for name in text_columns:
            if not row[positions[name]].strip():
                raise ValueError(f"{location}, column {name!r}: missing value; enter a value for this row")
        if records is not None:
            records.add_row(location, original[:data_width], values)
        yield location, values
    if line == header_line and not allow_empty:
        raise ValueError(f"{path}: line {header_line}: expected at least one data row below the header")


def _parse_scores(path: Path, file: TextIO, records: Optional[_BatchRecords] = None) -> list[Decimal]:
    return [score for _, (score,) in _csv_values(path, file, ("score",), records=records)]


def read_scores(path: Path, *, records: Optional[_BatchRecords] = None) -> list[Decimal]:
    with path.open(encoding="utf-8-sig", newline="") as file:
        return _parse_scores(path, file, records)


def _interval_context() -> Context:
    return Context(prec=_INTERVAL_PRECISION, Emin=MIN_EMIN, Emax=MAX_EMAX,
                   traps=[Inexact, InvalidOperation, Overflow])


def _interval_difference(context: Context, left: Decimal, right: Decimal, location: str, actual: str) -> Decimal:
    try:
        return context.subtract(left, right)
    except DecimalException as error:
        raise ValueError(f"{location}: difference from column {actual!r} exceeds the exact decimal range "
                         f"({_INTERVAL_PRECISION} significant digits). Rescale both CSV files.") from error


def _parse_intervals(
    path: Path, file: TextIO, columns: _IntervalColumns, records: Optional[_BatchRecords] = None,
) -> list[Decimal]:
    """Parse ordered signed distances from outcomes to their base intervals."""
    # Bound the work for extreme exponents while preserving exact score ties.
    context = _interval_context()
    actual_name, lower_name, upper_name = columns
    hint = (" Select custom headers with --actual-column, --lower-column, and --upper-column "
            "on plan --intervals or check --intervals. With audit, use the headers saved in the plan "
            "or select them on audit if the plan has no column names.")
    scores = []
    for location, (y, lower, upper) in _csv_values(path, file, columns, records=records, missing_columns_hint=hint):
        if lower > upper:
            raise ValueError(f"{location}, column {upper_name!r}: must be greater than or equal to {lower_name}. "
                             "Correct the bounds or swap the selected bound columns.")
        below = _interval_difference(context, lower, y, f"{location}, column {lower_name!r}", actual_name)
        above = _interval_difference(context, y, upper, f"{location}, column {upper_name!r}", actual_name)
        scores.append(max(below, above))
        if records is not None and records.interval_distances is not None:
            records.interval_distances.append((below, above))
    return scores


def read_intervals(
    path: Path, *, records: Optional[_BatchRecords] = None, columns: _IntervalColumns = _INTERVAL_COLUMNS,
) -> list[Decimal]:
    with path.open(encoding="utf-8-sig", newline="") as file:
        return _parse_intervals(path, file, columns, records)


def _read_input(
    path: Path, interval_columns: Optional[_IntervalColumns], *, records: Optional[_BatchRecords] = None,
) -> list[Decimal]:
    if interval_columns is None:
        return read_scores(path, records=records)
    return read_intervals(path, records=records, columns=interval_columns)


def _read_fingerprinted_input(
    path: Path, interval_columns: Optional[_IntervalColumns], expected: Optional[str] = None,
    *, records: Optional[_BatchRecords] = None,
) -> tuple[list[Decimal], str]:
    # Verify and parse the same bytes so a replacement during audit cannot
    # cause us to score a different file from the one whose digest we checked.
    content = path.read_bytes()
    digest = sha256(content).hexdigest()
    if expected is not None and digest != expected:
        raise ValueError(f"{path}: SHA-256 does not match the frozen plan")
    with StringIO(content.decode("utf-8-sig"), newline="") as file:
        if interval_columns is None:
            return _parse_scores(path, file, records), digest
        return _parse_intervals(path, file, interval_columns, records), digest


def parse_tie_seed(value: object) -> Optional[int]:
    if value is None:
        return None
    error_message = "tie_seed must be null, a nonnegative integer, or a hexadecimal replay string"
    if isinstance(value, str):
        digits = value.strip()
        try:
            code = int(digits, 16 if digits.lower().startswith("0x") else 10)
        except ValueError as error:
            raise ValueError(error_message) from error
    elif type(value) is int:
        code = value
    else:
        raise ValueError(error_message)
    if code < 0:
        raise ValueError(error_message)
    return code


def _unique_plan_object(pairs: list[tuple[str, object]]) -> dict[str, object]:
    data: dict[str, object] = {}
    for key, value in pairs:
        if key in data:
            raise ValueError(f"duplicate plan key {key!r}")
        data[key] = value
    return data


def _read_frozen_plan(
    path: Path, expected_sha256: Optional[str] = None,
) -> tuple[AuditPlan, Fraction, Optional[int], Optional[InputDigests], Optional[_AnalysisSettings]]:
    content = path.read_bytes()
    if expected_sha256 is not None and sha256(content).hexdigest() != expected_sha256:
        raise ValueError(f"{path}: plan SHA-256 does not match the recorded fingerprint")
    data = json.loads(content.decode("utf-8-sig"), object_pairs_hook=_unique_plan_object)
    required = {"n_calibration", "rank", "batch_size", "windows", "alpha"}
    settings_fields = {"analysis_mode", "alarm_rule"}
    input_fields = {"input_format", "coverage", "interval_columns"}
    optional = {"tie_seed", "input_sha256"} | input_fields | settings_fields
    if not isinstance(data, dict) or not required <= data.keys() <= required | optional:
        raise ValueError("plan must contain n_calibration, rank, batch_size, windows and alpha. "
                         "Allowed additional fields are tie_seed, input_sha256, input_format, coverage, "
                         "interval_columns, analysis_mode and alarm_rule")
    if not isinstance(data["windows"], list):
        raise ValueError("plan windows must be an array of integers")
    for key in ("n_calibration", "rank", "batch_size"):
        if type(data[key]) is not int:
            raise ValueError(f"plan {key} must be an integer")
    digests = data.get("input_sha256")
    if "input_sha256" in data and (
        not isinstance(digests, dict) or digests.keys() != {"calibration", "batch"} or
        any(not isinstance(digest, str) or not _SHA256.fullmatch(digest) for digest in digests.values())
    ):
        raise ValueError("plan input_sha256 must contain lowercase SHA-256 strings for calibration and batch")
    tie_seed = parse_tie_seed(data.get("tie_seed"))
    settings = None
    if (settings_fields | input_fields) & data.keys():
        if not settings_fields <= data.keys():
            raise ValueError("plan must specify analysis_mode and alarm_rule together")
        if data["analysis_mode"] not in _ANALYSIS_MODES or data["alarm_rule"] not in _ALARM_RULES:
            raise ValueError("plan analysis_mode must be randomized or closed, and alarm_rule must be product or count")
        input_format = data.get("input_format", "score")
        if input_format not in _INPUT_FORMATS:
            raise ValueError("plan input_format must be score or intervals")
        coverage = data.get("coverage")
        if "coverage" in data:
            rank = math.ceil((data["n_calibration"] + 1) * parse_coverage(coverage))
            if data["rank"] != rank:
                raise ValueError("plan coverage does not match the frozen rank")
        interval_columns = None
        if "interval_columns" in data:
            if input_format != "intervals":
                raise ValueError(f"{path}: interval_columns requires input_format 'intervals'. "
                                 "Create the plan with plan --intervals or remove interval_columns for score CSVs.")
            mapping = data["interval_columns"]
            if (not isinstance(mapping, dict) or mapping.keys() != set(_INTERVAL_COLUMN_ROLES) or
                    any(not isinstance(name, str) or not name.strip() for name in mapping.values())):
                raise ValueError(f"{path}: interval_columns needs nonempty CSV header names for actual, lower, "
                                 "and upper. Recreate the plan with plan --intervals and the column options.")
            interval_columns = cast(_IntervalColumns, tuple(mapping[role].strip().casefold()
                                                           for role in _INTERVAL_COLUMN_ROLES))
        settings = _AnalysisSettings(data["analysis_mode"], data["alarm_rule"], input_format, coverage, interval_columns)
    elif expected_sha256 is not None:
        raise ValueError("plan SHA-256 requires explicit analysis_mode and alarm_rule. Recreate this legacy plan.")
    plan = AuditPlan(data["n_calibration"], data["rank"], data["batch_size"],
                     tuple(data["windows"]))
    return plan, parse_alpha(data["alpha"]), tie_seed, digests, settings


def read_plan(path: Path) -> tuple[AuditPlan, Fraction, Optional[int]]:
    plan, alpha, tie_seed, _, _ = _read_frozen_plan(path)
    return plan, alpha, tie_seed


def plan_payload(
    plan: AuditPlan, alpha: Fraction, tie_seed: Optional[int], input_sha256: Optional[InputDigests] = None,
    *, settings: Optional[_AnalysisSettings] = None,
) -> dict:
    payload = {
        "n_calibration": plan.n_calibration, "rank": plan.rank,
        "batch_size": plan.batch_size, "windows": list(plan.windows),
        "alpha": encode_rational(alpha)[0], "tie_seed": hex(tie_seed) if tie_seed is not None else None,
    }
    if input_sha256 is not None:
        payload["input_sha256"] = input_sha256
    if settings is not None:
        payload.update(analysis_mode=settings.analysis_mode, alarm_rule=settings.alarm_rule)
        if settings.input_format != "score":
            payload["input_format"] = settings.input_format
        if settings.coverage is not None:
            payload["coverage"] = settings.coverage
        if settings.interval_columns is not None:
            payload["interval_columns"] = dict(zip(_INTERVAL_COLUMN_ROLES, settings.interval_columns))
    return payload


def _check_input_sizes(plan: AuditPlan, calibration_size: int, batch_size: int) -> None:
    if calibration_size != plan.n_calibration:
        raise ValueError(f"calibration size {calibration_size} does not match plan "
                         f"({plan.n_calibration})")
    if batch_size != plan.batch_size:
        raise ValueError(f"batch size {batch_size} does not match plan ({plan.batch_size})")


def report_threshold(value: InputScore) -> Union[str, float, int]:
    if isinstance(value, Decimal):
        approximate = float(value)
        if not math.isfinite(approximate) or Decimal(str(approximate)) != value:
            return str(value)
        return approximate
    if isinstance(value, Fraction):
        return str(value)
    return value


def _probability_payload(value: Fraction) -> dict:
    exact, encoding = encode_rational(value)
    approximate = float(value)
    payload = {"exact": exact, "value": approximate}
    if value > 0 and approximate == 0:
        context = Context(prec=8, Emin=MIN_EMIN, Emax=MAX_EMAX)
        positive_approximation = context.divide(value.numerator, value.denominator)
        payload.update(value=None, scientific=format(positive_approximation, ".7e"))
    if encoding is not None:
        payload["exact_encoding"] = encoding
    return payload


def score_report(
    plan: AuditPlan, alpha: Fraction, tie_seed: Optional[int],
    calibration: Sequence[InputScore], batch: Sequence[InputScore],
    *, closed: bool = False, input_sha256: Optional[InputDigests] = None,
    settings: Optional[_AnalysisSettings] = None,
) -> dict:
    alarm_rule = "product"
    if settings is not None:
        if closed and settings.analysis_mode != "closed":
            raise ValueError("--closed conflicts with the analysis mode fixed in the plan")
        closed = settings.analysis_mode == "closed"
        alarm_rule = settings.alarm_rule
    if closed and tie_seed is not None:
        raise ValueError("--closed cannot be used with a fixed tie_seed")
    _check_input_sizes(plan, len(calibration), len(batch))
    distinct = None
    if all(isinstance(score, Decimal) for scores in (calibration, batch) for score in scores):
        # Dense ranks preserve exact decimal equalities without expanding exponents.
        distinct = sorted(set(calibration) | set(batch))
        ranks = {score: i for i, score in enumerate(distinct)}
        calibration_scores: Sequence[Score] = [ranks[score] for score in calibration]
        batch_scores: Sequence[Score] = [ranks[score] for score in batch]
    else:
        calibration_scores = cast(Sequence[Score], calibration)
        batch_scores = cast(Sequence[Score], batch)
    audit = ExactAudit(plan)
    tie_seed_used = None
    exact_size = None
    size_encoding = None
    if closed:
        scored_closed = score_closed_batch(audit, calibration_scores, batch_scores)
        raw_threshold = scored_closed.threshold
        misses = scored_closed.misses
        stat = audit.evaluate(misses)
        p_values = {"count": scored_closed.p_count, "product_bound": scored_closed.p_product_bound}
        product_p = scored_closed.p_product_bound
        extra = {
            "tie_mode": "closed",
            "tied_audit_count": scored_closed.tied_audit_count,
            "calibration_method": scored_closed.calibration_method,
        }
    else:
        scored = score_batch(calibration_scores, batch_scores, plan, tie_seed=tie_seed)
        raw_threshold = scored.threshold
        misses = scored.misses
        tie_seed_used = scored.tie_seed
        stat = audit.evaluate(misses)
        p_values = {
            "count": stat.p_count, "scan": stat.p_scan, "product": stat.p_product,
            "min": stat.p_min, "iid": stat.p_iid,
        }
        product_p = stat.p_product
        extra = {}
        if tie_seed is None:
            exact_size, size_encoding = encode_rational(audit.null_size(alarm_rule, alpha))
        if tie_seed is not None or scored.tie_seed is not None:
            extra["tie_mode"] = "replay" if tie_seed is not None else "random"

    threshold = raw_threshold if distinct is None else distinct[int(raw_threshold)]
    miss_count = sum(misses)
    decision_p = p_values["count"] if alarm_rule == "count" else product_p
    alert = decision_p <= alpha
    report = {
        "plan": plan_payload(plan, alpha, tie_seed, input_sha256, settings=settings),
        "threshold": report_threshold(threshold),
        "tie_seed_used": hex(tie_seed_used) if tie_seed_used is not None else None,
        "miss_count": miss_count,
        "miss_positions": [i for i, miss in enumerate(misses, 1) if miss],
        "coverage": (plan.batch_size - miss_count) / plan.batch_size,
        "strongest_window": stat.window if stat.p_scan < 1 else None,
    }
    report["p_values"] = {method: _probability_payload(value) for method, value in p_values.items()}
    if alarm_rule == "product":
        report.update(product_alert=alert, exact_product_size=exact_size)
    if settings is not None:
        report.update(alert=alert, exact_alarm_size=exact_size)
    report.update(extra)
    if size_encoding is not None:
        if alarm_rule == "product":
            report["exact_product_size_encoding"] = size_encoding
        if settings is not None:
            report["exact_alarm_size_encoding"] = size_encoding
    return report


def _format_probability(result: dict) -> str:
    if "scientific" in result:
        return result["scientific"]
    return format(result["value"], ".8g")


def _one_line(value: str) -> str:
    return "".join(c if c.isprintable() else ascii(c)[1:-1] for c in value.strip()) or "(blank)"


def _print_interval_misses(report: dict, distances: Sequence[tuple[Decimal, Decimal]]) -> None:
    cutoff = Decimal(str(report["threshold"]))
    below = above = both = ties = 0
    for row in report["miss_positions"]:
        lower_distance, upper_distance = distances[row - 1]
        if lower_distance > cutoff and upper_distance > cutoff:
            both += 1
        elif lower_distance > cutoff:
            below += 1
        elif upper_distance > cutoff:
            above += 1
        else:
            ties += 1
    split = [f"{below} below", f"{above} above"]
    if both:
        split.append(f"{both} outside both bounds")
    if ties:
        split.append(f"{ties} at the cutoff")
    if report["strongest_window"] is not None:
        follow_up = "Check forecasts and actuals in the strongest window."
    elif report["miss_count"]:
        follow_up = "Check forecast and actual timestamps and interval widths."
    else:
        follow_up = "Continue monitoring the next batch."
    print(f"Misses by direction: {', '.join(split)}. Next: {follow_up}")


def print_report(
    report: dict, batch: Path, *, alert: bool, details: bool = False,
    records: Optional[_BatchRecords] = None,
) -> None:
    plan = report["plan"]
    alarm_rule = plan.get("alarm_rule", "product")
    verdict = "ALERT" if alert else "No alert"
    replay = report.get("tie_mode") == "replay"
    closed = report.get("tie_mode") == "closed"
    decision_method = "product_bound" if closed and alarm_rule == "product" else alarm_rule
    decision = report["p_values"][decision_method]
    shown = _format_probability(decision)
    alpha = parse_alpha(plan["alpha"])
    level = _format_probability(_probability_payload(alpha))
    if Fraction(Decimal(level)) != alpha:
        level = plan["alpha"]
    rounded = Fraction(Decimal(shown))
    if ((rounded <= alpha) != alert or
            (rounded == alpha) != (decision["exact"] == plan["alpha"])):
        shown = f"{decision['exact']} (exact)"
    label = "Miss count" if alarm_rule == "count" else "Count and clustering"
    metric = "p"
    if closed:
        metric = "p-value upper bound" if alarm_rule == "product" else "conservative p"
    print(f"{verdict}: {label} {metric} = {shown} (limit {level}). Review {batch}.")
    print(f"Batch: {report['miss_count']}/{plan['batch_size']} missed ({report['coverage']:.1%} covered).")
    if plan.get("input_format") == "intervals":
        print(f"Interval adjustment: {report['threshold']} per side (subtract from lower, add to upper).")
    widths = ", ".join(map(str, plan["windows"]))
    unit = "row" if plan["windows"] == [1] else "rows"
    print(f"Windows checked: {widths} {unit}.")
    if report["strongest_window"] is None:
        print("No window stands out for clustering.")
    else:
        start, end, misses = report["strongest_window"]
        noun = "miss" if misses == 1 else "misses"
        endpoints = ""
        if records is not None and records.ids:
            label = _one_line(records.id_label)
            first, last = (_one_line(records.ids[index - 1]) for index in (start, end))
            endpoints = f" ({label}: {first} to {last})"
        print(f"Strongest window: rows {start}–{end}, {misses} {noun}{endpoints}.")
    if records is not None and records.interval_distances:
        _print_interval_misses(report, records.interval_distances)
    if replay:
        print("Scope: replay only. The fresh-draw false-alarm guarantee does not apply.")
    else:
        ties = "Cutoff ties count as covered." if closed else "Cutoff ties are broken at random."
        print(f"Scope: one batch fixed in advance, with exchangeable scores. {ties}")
    if details:
        print(f"Cutoff score: {report['threshold']}.")
        labels = {"iid": "iid (comparison only)", "product_bound": "product upper bound"}
        for method, result in report["p_values"].items():
            if method != decision_method:
                detail = labels.get(method, f"{method} (diagnostic)")
                print(f"  {detail:<22} p = {_format_probability(result)}")
        if closed:
            ties = report["tied_audit_count"]
            scores = "score" if ties == 1 else "scores"
            print(f"{ties} {scores} equal to the cutoff counted as covered. "
                  f"Calibration: {report['calibration_method']}.")
        if report["tie_seed_used"] is not None:
            print(f"Tie replay code: {report['tie_seed_used']}")
        verified = []
        if "plan_sha256" in report:
            verified.append("the saved plan")
        if "input_sha256" in plan:
            verified.append("both input files")
        if verified:
            print(f"SHA-256 verified for {' and '.join(verified)}.")


def _append_headers(fields: list[str], appended: Sequence[str]) -> list[str]:
    used = {name.strip().casefold() for name in fields}
    headers = fields.copy()
    for name in appended:
        candidate, number = name, 2
        while candidate.casefold() in used:
            candidate = f"{name}_{number}"
            number += 1
        headers.append(candidate)
        used.add(candidate.casefold())
    return headers


def _calibrated_value(
    context: Context, value: Decimal, adjustment: Decimal, location: str, column: str,
) -> Decimal:
    if not adjustment:
        return value
    try:
        return context.add(value, adjustment)
    except DecimalException as error:
        raise ValueError(f"{location}, column {column!r}: calibrated bound exceeds the exact decimal range "
                         f"({_INTERVAL_PRECISION} significant digits); rescale both CSV files") from error


def _write_misses(
    path: Path, records: _BatchRecords, report: dict, interval_columns: Optional[_IntervalColumns],
    inputs: Sequence[Path], *, overwrite: bool,
) -> None:
    destination = path.resolve()
    exists = destination.exists()
    if any(destination == source.resolve() or (exists and destination.samefile(source)) for source in inputs):
        raise ValueError(f"{path}: misses output matches an input file; choose a different output file")

    actual_name, lower_name, upper_name = interval_columns or _INTERVAL_COLUMNS
    # The report preserves decimal cutoffs that cannot round-trip as a float.
    cutoff = Decimal(str(report["threshold"])) if interval_columns is not None else None
    misses = set(report["miss_positions"])
    context = _interval_context()
    temporary = None
    try:
        if not overwrite and (exists or path.is_symlink()):
            raise FileExistsError
        # Publish only after the full export is written, even if a bound fails.
        with NamedTemporaryFile(mode="w", dir=path.parent, encoding="utf-8", newline="", delete=False) as file:
            temporary = Path(file.name)
            writer = csv.writer(file)
            appended: tuple[str, ...] = _MISS_COLUMNS
            include_actual = False
            if cutoff is not None:
                appended = _INTERVAL_MISS_COLUMNS
                y_index = next(index for index, name in enumerate(records.header)
                               if name.strip().casefold() == actual_name)
                include_actual = any(record.fields[y_index] != str(record.values[0]) for record in records.rows)
                if include_actual:
                    appended = (*appended, "actual_y")
            writer.writerow(_append_headers(records.header, appended))
            for index, record in enumerate(records.rows, 1):
                row = [*record.fields, index, "true" if index in misses else "false"]
                if cutoff is not None:
                    y, lower, upper = record.values
                    row.extend((
                        _calibrated_value(context, lower, cutoff.copy_negate(), record.location, lower_name),
                        _calibrated_value(context, upper, cutoff, record.location, upper_name),
                    ))
                    if include_actual:
                        row.append(y)
                writer.writerow(row)
        if overwrite:
            try:
                mode = S_IMODE(path.stat().st_mode)
            except FileNotFoundError:
                pass
            else:
                temporary.chmod(mode)
            temporary.replace(path)
            temporary = None
        else:
            # The hard link fails if another writer has published at this path.
            os.link(temporary, path)
    except FileExistsError as error:
        raise ValueError(f"{path}: misses output already exists; choose a new file "
                         "or pass --overwrite-misses-output to replace it") from error
    except OSError as error:
        raise ValueError(f"{path}: cannot write misses output ({error.strerror}); choose a writable file") from error
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def parse_coverage(value: str) -> Fraction:
    if not isinstance(value, str):
        raise ValueError("coverage must be a decimal string such as 0.9")
    try:
        coverage = Fraction(Decimal(value.strip()))
    except (InvalidOperation, OverflowError, ValueError) as error:
        raise ValueError("coverage must be a decimal such as 0.9") from error
    if not 0 < coverage < 1:
        raise ValueError("coverage must be strictly between zero and one")
    return coverage


def default_windows(batch_size: int) -> tuple[int, ...]:
    """Choose short fixed widths, avoiding whole-batch scans when possible."""
    if batch_size <= 2:
        return (batch_size,)
    return tuple(sorted({min(width, batch_size - 1) for width in (4, 7)}))


def parse_windows(value: Optional[str]) -> Optional[tuple[int, ...]]:
    if value is None:
        return None
    try:
        return tuple(int(width) for width in value.split(","))
    except ValueError as error:
        raise ValueError("windows must be comma-separated integers") from error


def direct_plan(n_calibration: int, batch_size: int, coverage: Fraction,
                windows: Optional[tuple[int, ...]] = None) -> AuditPlan:
    """Build the plan for a split-conformal cutoff at the given target coverage."""
    rank = math.ceil((n_calibration + 1) * coverage)
    if rank > n_calibration:
        needed = math.ceil(coverage / (1 - coverage))
        raise ValueError(f"{n_calibration} calibration scores cannot give coverage {float(coverage):g}. "
                         f"At least {needed} are needed.")
    return AuditPlan(n_calibration, rank, batch_size, windows or default_windows(batch_size))


class _StoreOnce(argparse.Action):
    def __call__(self, parser: argparse.ArgumentParser, namespace: argparse.Namespace,
                 values: Union[str, int, Path], option_string: Optional[str] = None) -> None:
        seen = vars(namespace).setdefault("_seen_options", set())
        if self.dest in seen:
            previous = getattr(namespace, self.dest)
            raise argparse.ArgumentError(
                self, f"provided more than once with values {str(previous)!r} and {str(values)!r}; supply it once",
            )
        seen.add(self.dest)
        setattr(namespace, self.dest, values)


def _evaluation_interval_columns(
    args: argparse.Namespace, input_format: str, defaults: _IntervalColumns = _INTERVAL_COLUMNS,
) -> Optional[_IntervalColumns]:
    requested = (args.actual_column, args.lower_column, args.upper_column)
    if input_format == "score":
        used = [option for option, name in zip(_INTERVAL_COLUMN_OPTIONS, requested) if name is not None]
        if used:
            correction = "use check --intervals" if args.command == "check" else "create a plan with plan --intervals"
            raise ValueError(f"Column selection requires interval CSVs. Remove {', '.join(used)} or {correction}.")
        return None
    columns = cast(_IntervalColumns, tuple(default if name is None else name.strip().casefold()
                                          for name, default in zip(requested, defaults)))
    for option, name in zip(_INTERVAL_COLUMN_OPTIONS, columns):
        if not name:
            raise ValueError(f"{option} needs a nonempty column name from the CSV header")
    return columns


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        prog="conformal-batch-audit",
        description="Check whether the misses in one batch of split-conformal predictions are too many or too clustered.")
    sub = parser.add_subparsers(dest="command", required=True)
    design = sub.add_parser("plan", help="check the workspace and write a frozen audit design")
    design.add_argument("--n-calibration", type=int, required=True, action=_StoreOnce)
    cutoff = design.add_mutually_exclusive_group(required=True)
    cutoff.add_argument("--rank", type=int, action=_StoreOnce, help="one-based calibration cutoff rank")
    cutoff.add_argument("--coverage", action=_StoreOnce,
                        help="target coverage used to choose the cutoff rank, such as 0.9")
    design.add_argument("--batch-size", type=int, required=True, action=_StoreOnce)
    design.add_argument("--windows", action=_StoreOnce, help=_WINDOW_HELP)
    design.add_argument("--intervals", action="store_true", help="freeze interval CSVs as the input format")
    design.add_argument("--alpha", default="0.05", action=_StoreOnce)
    design.add_argument("--tie-seed", action=_StoreOnce, help="optional hexadecimal code for replaying tied scores")
    design.add_argument("--closed", action="store_true", help="freeze closed endpoints for cutoff ties")
    design.add_argument("--alarm-rule", choices=_ALARM_RULES, default="product", action=_StoreOnce,
                        help="freeze the statistic that decides the alert (default: product)")
    design.add_argument("--calibration", type=Path, action=_StoreOnce,
                        help="bind this exact calibration CSV to the plan")
    design.add_argument("--batch", type=Path, action=_StoreOnce, help="bind this exact ordered batch CSV to the plan")
    audit = sub.add_parser("audit", help="evaluate ordered score or interval rows under a saved plan")
    audit.add_argument("--plan", type=Path, required=True, action=_StoreOnce)
    audit.add_argument("--plan-sha256", action=_StoreOnce,
                       help="verify a separately recorded SHA-256 of the exact plan bytes")
    audit.add_argument("--calibration", type=Path, required=True, action=_StoreOnce)
    audit.add_argument("--batch", type=Path, required=True, action=_StoreOnce)
    audit.add_argument("--closed", action="store_true",
                       help="cover cutoff ties in a legacy plan without frozen analysis settings")
    quick = sub.add_parser("check", help="audit one batch from two CSV files, without a plan file")
    quick.add_argument("--calibration", type=Path, required=True, action=_StoreOnce)
    quick.add_argument("--batch", type=Path, required=True, action=_StoreOnce)
    quick.add_argument("--intervals", action="store_true",
                       help="read actual values and interval limits in both files instead of score")
    quick.add_argument("--coverage", required=True, action=_StoreOnce,
                       help="target coverage of the prediction sets, such as 0.9")
    quick.add_argument("--windows", action=_StoreOnce, help=_WINDOW_HELP)
    quick.add_argument("--alpha", default="0.05", action=_StoreOnce)
    quick.add_argument("--closed", action="store_true", help="count cutoff ties as covered")
    quick.add_argument("--tie-seed", action=_StoreOnce, help="optional hexadecimal code for replaying tied scores")
    for evaluator in (audit, quick):
        evaluator.add_argument("--misses-output", type=Path, metavar="FILE",
                               help="write every batch row with its miss flag and any calibrated interval")
        evaluator.add_argument("--overwrite-misses-output", action="store_true",
                               help="allow replacing an existing misses output file")
        evaluator.add_argument("--id-column", metavar="COLUMN",
                               help="batch column for window endpoints. Text defaults to timestamp, time, or id. "
                                    "Set this option to include endpoint IDs in JSON.")
        output = evaluator.add_mutually_exclusive_group()
        output.add_argument("--json", action="store_true", help="emit machine-readable exact tails")
        output.add_argument("--details", action="store_true", help="show diagnostics and verification details")
    issued = sub.add_parser("review-intervals", help="describe coverage of the intervals that were issued")
    grouped = sub.add_parser("summarize-intervals", help="summarize issued interval coverage by operating date")
    compare = sub.add_parser("compare-intervals", help="compare coverage and width on matching targets from two versions")
    for intervals in (issued, grouped, compare):
        intervals.add_argument("--batch", type=Path, required=True, action=_StoreOnce, help="CSV of issued intervals")
    for intervals in (design, audit, quick, issued, grouped, compare):
        for option, default, label in zip(_INTERVAL_COLUMN_OPTIONS, _INTERVAL_COLUMNS,
                                          ("actual value", "lower limit", "upper limit")):
            intervals.add_argument(option, default=default if intervals in (issued, grouped, compare) else None,
                                   action=_StoreOnce,
                                   help=f"{label} column (default: {default})")
    for intervals in (issued, compare):
        intervals.add_argument("--time-column", default="timestamp", action=_StoreOnce,
                               help="target date or time column (default: timestamp)")
    for intervals in (issued, grouped, compare):
        intervals.add_argument("--day-first", action="store_true",
                               help="read slash dates with the year last as day/month/year")
    for intervals in (issued, grouped):
        intervals.add_argument("--decimal-comma-csv", action="store_true",
                               help="read semicolon-separated input with ungrouped decimal-comma numbers")
    issued.add_argument("--model-column", action=_StoreOnce,
                        help="model version column (defaults to model_version, Model Version, or Model if present)")
    issued.add_argument("--misses-only", action="store_true",
                        help="export only missed rows while reporting coverage over the full input")
    compare.add_argument("--model-column", default="model_version", action=_StoreOnce,
                         help="model version column (default: model_version)")
    grouped.add_argument("--group-by", required=True, action=_StoreOnce, metavar="COLUMNS",
                         help="comma-separated group columns, starting with the operating date "
                              "or, with --by-week, a timestamp column. "
                              "A model_version group column is optional if absent.")
    grouped.add_argument("--by-week", action="store_true",
                         help="group by Monday of the local date in the first --group-by column")
    grouped.add_argument("--include-miss-rate", action="store_true",
                         help="report the percentage outside the issued limits for each group and overall")
    grouped.add_argument("--id-column", required=True, action=_StoreOnce, metavar="COLUMN",
                         help="source record key for the largest miss and any reported run endpoints")
    grouped.add_argument("--time-column", action=_StoreOnce, metavar="COLUMN",
                         help="target time column for miss runs (requires --interval-minutes)")
    grouped.add_argument("--interval-minutes", type=int, action=_StoreOnce, metavar="MINUTES",
                         help="positive sampling interval for miss runs (requires --time-column)")
    compare.add_argument("--feeder-column", default="feeder_id", action=_StoreOnce,
                         help="feeder key column (default: feeder_id)")
    compare.add_argument("--id-column", action=_StoreOnce, metavar="COLUMN",
                         help="write original forecast keys in the detail or sign-off report")
    compare.add_argument("--old-version", action=_StoreOnce, metavar="NAME",
                         help="old model version for sign-off (requires --new-version and --id-column)")
    compare.add_argument("--new-version", action=_StoreOnce, metavar="NAME",
                         help="new model version for sign-off (requires --old-version and --id-column)")
    compare.add_argument("--roster", type=Path, action=_StoreOnce, metavar="CSV",
                         help="expected feeder and target times for sign-off, including targets with no forecasts")
    compare.add_argument("--roster-feeder-column", action=_StoreOnce, metavar="COLUMN",
                         help="roster feeder column (defaults to --feeder-column)")
    compare.add_argument("--roster-time-column", action=_StoreOnce, metavar="COLUMN",
                         help="roster target time column (defaults to --time-column)")
    compare.add_argument("--coverage", default="0.9", action=_StoreOnce,
                         help="nominal coverage of the supplied intervals for the report (default: 0.9)")
    compare.add_argument("--peak-hours", action=_StoreOnce, metavar="HH:MM-HH:MM",
                         help="local clock range with the start included and end excluded")
    clock = compare.add_mutually_exclusive_group()
    clock.add_argument("--utc-offset", action=_StoreOnce, metavar="+HH:MM",
                       help="local UTC offset for filtering offset timestamps, such as --utc-offset=-07:00")
    clock.add_argument("--time-zone", action=_StoreOnce, metavar="AREA/CITY",
                       help="IANA time zone for peak hours across clock changes, such as America/Toronto")
    for intervals in (issued, grouped, compare):
        intervals.add_argument("--unit", required=True, action=_StoreOnce, help="shared unit for actual and limits, such as MW")
    daily = sub.add_parser("summarize-audits", help="write one row per batch from existing audit exports")
    daily_input = daily.add_mutually_exclusive_group(required=True)
    daily_input.add_argument("--day", nargs=3, action="append", metavar=("DATE", "JSON", "CSV"),
                             help="batch date, audit JSON, and matching misses CSV; repeat for each day")
    daily_input.add_argument("--batch", nargs=4, action="append", metavar=("DATE", "LABEL", "JSON", "CSV"),
                             help="labeled batch with audit JSON and matching misses CSV; repeat for each batch")
    daily.add_argument("--time-column", action=_StoreOnce, metavar="COLUMN",
                       help="original column in each detail CSV for strongest-window timestamps")
    for handoff in (issued, daily, grouped, compare):
        handoff.add_argument("--output", type=Path, required=True, action=_StoreOnce, metavar="FILE",
                             help="write the report to this file")
        handoff.add_argument("--format", choices=("csv", "markdown"), default="csv", action=_StoreOnce,
                             help="report format (default: csv)")
        handoff.add_argument("--overwrite-output", action="store_true", help="allow replacing the output file")
    args = parser.parse_args(argv)

    try:
        if args.command == "review-intervals":
            from .issued_intervals import review_intervals

            review_intervals(args.batch, (args.actual_column, args.lower_column, args.upper_column),
                             args.time_column, args.model_column, args.unit,
                             output=args.output, markdown=args.format == "markdown", overwrite=args.overwrite_output,
                             day_first=args.day_first, decimal_comma_csv=args.decimal_comma_csv,
                             misses_only=args.misses_only)
            return 0
        if args.command == "summarize-intervals":
            from .issued_intervals import summarize_intervals

            summarize_intervals(args.batch, (args.actual_column, args.lower_column, args.upper_column),
                                args.group_by, args.id_column, args.unit, output=args.output,
                                markdown=args.format == "markdown", overwrite=args.overwrite_output,
                                time_column=args.time_column, interval_minutes=args.interval_minutes,
                                day_first=args.day_first, by_week=args.by_week,
                                decimal_comma_csv=args.decimal_comma_csv, include_miss_rate=args.include_miss_rate)
            return 0
        if args.command == "compare-intervals":
            from .interval_comparison import compare_intervals

            compare_intervals(args.batch, (args.actual_column, args.lower_column, args.upper_column),
                              args.feeder_column, args.model_column, args.time_column, args.unit,
                              coverage=args.coverage, peak_hours=args.peak_hours, utc_offset=args.utc_offset,
                              output=args.output, markdown=args.format == "markdown", overwrite=args.overwrite_output,
                              id_column=args.id_column, old_version=args.old_version, new_version=args.new_version,
                              roster=args.roster, roster_feeder_column=args.roster_feeder_column,
                              roster_time_column=args.roster_time_column, time_zone=args.time_zone,
                              day_first=args.day_first)
            return 0
        if args.command == "summarize-audits":
            from .daily_report import daily_report

            daily_report(args.day or args.batch, output=args.output, markdown=args.format == "markdown",
                         overwrite=args.overwrite_output, time_column=args.time_column, labeled=args.batch is not None)
            return 0
        if args.calibration is not None and args.batch is not None:
            if args.calibration == args.batch or args.calibration.samefile(args.batch):
                raise ValueError(f"--calibration {args.calibration} and --batch {args.batch} refer to the same file; "
                                 "supply a separate CSV for the held-out batch")
        if args.command in ("check", "audit"):
            records = _BatchRecords(args.id_column, args.misses_output is not None, json_output=args.json)
        if args.command == "check":
            input_format = "intervals" if args.intervals else "score"
            interval_columns = _evaluation_interval_columns(args, input_format)
            calibration = _read_input(args.calibration, interval_columns)
            batch = _read_input(args.batch, interval_columns, records=records)
            plan = direct_plan(len(calibration), len(batch), parse_coverage(args.coverage),
                               parse_windows(args.windows))
            preflight_plan(plan)
            settings = _AnalysisSettings("closed" if args.closed else "randomized", "product",
                                         input_format, args.coverage.strip())
            report = score_report(plan, parse_alpha(args.alpha), parse_tie_seed(args.tie_seed),
                                  calibration, batch, settings=settings)
        elif args.command == "plan":
            windows = parse_windows(args.windows) or default_windows(args.batch_size)
            if args.coverage is None:
                plan = AuditPlan(args.n_calibration, args.rank, args.batch_size, windows)
            else:
                plan = direct_plan(args.n_calibration, args.batch_size, parse_coverage(args.coverage), windows)
            tie_seed = parse_tie_seed(args.tie_seed)
            alpha = parse_alpha(args.alpha)
            input_format = "intervals" if args.intervals else "score"
            interval_columns = _evaluation_interval_columns(args, input_format)
            save_columns = any(name is not None for name in (args.actual_column, args.lower_column, args.upper_column))
            settings = _AnalysisSettings("closed" if args.closed else "randomized", args.alarm_rule, input_format,
                                         args.coverage.strip() if args.coverage is not None else None,
                                         interval_columns if save_columns else None)
            if args.closed and tie_seed is not None:
                raise ValueError("--closed cannot be used with a fixed tie_seed")
            if (args.calibration is None) != (args.batch is None):
                raise ValueError("--calibration and --batch must be supplied together when binding a plan")
            preflight_plan(plan)
            digests = None
            if args.calibration is not None:
                calibration, cal_digest = _read_fingerprinted_input(args.calibration, interval_columns)
                batch, batch_digest = _read_fingerprinted_input(args.batch, interval_columns)
                _check_input_sizes(plan, len(calibration), len(batch))
                digests = {"calibration": cal_digest, "batch": batch_digest}
            print(json.dumps(plan_payload(plan, alpha, tie_seed, digests, settings=settings), indent=2))
            return 0
        else:
            expected_sha256 = None
            if args.plan_sha256 is not None:
                expected_sha256 = args.plan_sha256.lower()
                if not _SHA256.fullmatch(expected_sha256):
                    raise ValueError("plan SHA-256 must be a 64-digit hexadecimal fingerprint")
            plan, alpha, tie_seed, digests, settings = _read_frozen_plan(args.plan, expected_sha256)
            input_format = settings.input_format if settings is not None else "score"
            saved_columns = settings.interval_columns if settings is not None else None
            interval_columns = _evaluation_interval_columns(args, input_format, saved_columns or _INTERVAL_COLUMNS)
            if saved_columns is not None and interval_columns is not None and interval_columns != saved_columns:
                conflicts = [f"{option} {name!r} (use {saved!r})"
                             for option, name, saved in zip(_INTERVAL_COLUMN_OPTIONS, interval_columns, saved_columns)
                             if name != saved]
                raise ValueError(f"{args.plan}: interval_columns conflicts with {', '.join(conflicts)}. "
                                 "Use the saved names or omit the conflicting options.")
            if digests is None:
                calibration = _read_input(args.calibration, interval_columns)
                batch = _read_input(args.batch, interval_columns, records=records)
            else:
                calibration, _ = _read_fingerprinted_input(args.calibration, interval_columns, digests["calibration"])
                batch, _ = _read_fingerprinted_input(args.batch, interval_columns, digests["batch"], records=records)
            report = score_report(plan, alpha, tie_seed, calibration, batch,
                                  closed=args.closed, input_sha256=digests, settings=settings)
            if expected_sha256 is not None:
                report["plan_sha256"] = expected_sha256
        if args.misses_output is not None:
            inputs = [args.calibration, args.batch]
            if args.command == "audit":
                inputs.append(args.plan)
            _write_misses(args.misses_output, records, report, interval_columns, inputs,
                          overwrite=args.overwrite_misses_output)
        alert = report["alert"] if "alert" in report else report["product_alert"]
        if args.json:
            window = report["strongest_window"]
            if args.id_column is not None and window is not None:
                start, end, _ = window
                report["strongest_window_endpoints"] = {
                    "column": records.id_label,
                    "start_id": records.ids[start - 1],
                    "end_id": records.ids[end - 1],
                }
            print(json.dumps(report, indent=2, allow_nan=False))
        else:
            print_report(report, args.batch, alert=alert, details=args.details, records=records)
        return int(alert)
    except (ValueError, TypeError, OSError, csv.Error) as error:
        parser.error(str(error))
    return 2


def console_main() -> int:
    """Keep console reports readable when stdout uses a legacy encoding."""
    sys.stdout.reconfigure(errors="backslashreplace")
    return main()


if __name__ == "__main__":
    raise SystemExit(console_main())
