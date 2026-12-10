"""Collect one or more daily audit reports and link their row details."""

from datetime import date
import json
import os
from pathlib import Path
from typing import Optional, Sequence

from .cli import _append_headers, _csv_rows, parse_coverage
from .report_io import parse_date, parse_timestamp, write_report


_HEADERS = ["Batch date", "Rows", "Audited coverage (%)", "Strongest window start (UTC)",
            "Strongest window end (UTC)", "Detail file", "Target coverage (%)", "Cutoff rank", "Windows (rows)"]
_TIME_COLUMNS = ("target_hour_utc", "timestamp", "time")


def _read_details(path: Path, report: dict) -> tuple[list[str], list[tuple[int, list[str]]]]:
    plan = report["plan"]
    appended = ["row_number", "missed"]
    if plan.get("input_format") == "intervals":
        appended.extend(("calibrated_lower", "calibrated_upper", "actual_y"))
    expected_misses = set(report["miss_positions"])
    with path.open(encoding="utf-8-sig", newline="") as file:
        rows = _csv_rows(path, file, preserve_padding=True)
        header_line, _, header = next(rows, (1, [], []))
        original = header[:-len(appended)]
        if not original or header != _append_headers(original, appended):
            raise ValueError(f"{path}: line {header_line}, column 'row_number': missing audit detail columns; "
                             "use the matching --misses-output CSV")
        number_column, missed_column = header[len(original):len(original) + 2]
        records = []
        for index, (line, fields, values) in enumerate(rows, 1):
            if len(fields) != len(header) or fields[len(original)] != str(index):
                raise ValueError(f"{path}: line {line}, column {number_column!r}: expected detail row {index}; "
                                 "use the unedited --misses-output CSV")
            missed = "true" if index in expected_misses else "false"
            if fields[len(original) + 1] != missed:
                raise ValueError(f"{path}: line {line}, column {missed_column!r}: flag disagrees with JSON; "
                                 "use the matching --misses-output CSV")
            records.append((line, values[:len(original)]))
    if len(records) != plan["batch_size"]:
        raise ValueError(f"{path}: expected {plan['batch_size']} detail rows from JSON; "
                         "use the matching --misses-output CSV")
    return [name.strip().casefold() for name in original], records


def _window_times(path: Path, report: dict, names: list[str],
                  records: list[tuple[int, list[str]]]) -> tuple[str, str]:
    if report["strongest_window"] is None:
        return "", ""
    start, end, _ = report["strongest_window"]
    first, last = records[start - 1], records[end - 1]
    columns = [name for name in _TIME_COLUMNS if name in names]
    if "strongest_window_endpoints" in report:
        endpoints = report["strongest_window_endpoints"]
        id_column = endpoints["column"].strip().casefold()
        if id_column not in names:
            raise ValueError(f"{path}: column {id_column!r} from the audit JSON is missing; "
                             "use the matching --misses-output CSV")
        id_index = names.index(id_column)
        for (line, row), key in ((first, "start_id"), (last, "end_id")):
            if row[id_index] != endpoints[key]:
                raise ValueError(f"{path}: line {line}, column {id_column!r}: endpoint disagrees with JSON; "
                                 "use the matching --misses-output CSV")
        if id_column in columns:
            columns.remove(id_column)
        columns.insert(0, id_column)
    if not columns:
        raise ValueError(f"{path}: column 'timestamp' is missing; rerun the audit with --id-column "
                         "pointing to a column with time zone offsets")

    def utc_time(value: str) -> Optional[str]:
        try:
            timestamp = parse_timestamp(value)
            if timestamp.endswith("Z"):
                return timestamp
        except ValueError:
            pass
        return None

    failed_at = None
    for column in columns:
        index = names.index(column)
        first_time, last_time = utc_time(first[1][index]), utc_time(last[1][index])
        if first_time and last_time:
            return first_time, last_time
        if failed_at is None:
            failed_at = first[0] if first_time is None else last[0]
    raise ValueError(f"{path}: line {failed_at}, column {columns[0]!r}: expected a timestamp with a time zone "
                     "such as 2024-01-16T06:00:00Z")


def _read_json(path: Path) -> tuple[dict, str]:
    try:
        with path.open(encoding="utf-8-sig") as file:
            report = json.load(file)
    except json.JSONDecodeError as error:
        raise ValueError(f"{path}: line {error.lineno}, column {error.colno}: invalid JSON; "
                         "use output from audit --json") from error

    try:
        plan = report["plan"]
        size, rank, widths = plan["batch_size"], plan["rank"], plan["windows"]
        misses = report["miss_positions"]
        window = report["strongest_window"]
        if type(size) is not int or size < 1 or type(rank) is not int or rank < 1:
            raise ValueError("invalid batch size or cutoff rank")
        if not widths or any(type(width) is not int or not 1 <= width <= size for width in widths):
            raise ValueError("invalid window widths")
        if (any(type(index) is not int or not 1 <= index <= size for index in misses)
                or len(set(misses)) != len(misses) or len(misses) != report["miss_count"]):
            raise ValueError("invalid miss positions or count")
        if report["coverage"] != (size - len(misses)) / size:
            raise ValueError("coverage disagrees with the miss count and batch size")
        if window is not None:
            start, end, count = window
            if (any(type(value) is not int for value in window) or not 1 <= start <= end <= size
                    or end - start + 1 not in widths or count != sum(start <= index <= end for index in misses)):
                raise ValueError("invalid strongest window")
        endpoints = report.get("strongest_window_endpoints")
        if "strongest_window_endpoints" in report and (
            window is None or any(not isinstance(endpoints[key], str) for key in ("column", "start_id", "end_id"))
        ):
            raise ValueError("invalid strongest window endpoints")
        target = f"{100 * float(parse_coverage(plan['coverage'])):.8g}" if "coverage" in plan else ""
    except (KeyError, TypeError, ValueError) as error:
        raise ValueError(f"{path}: invalid audit fields ({error}); use output from audit --json") from error
    return report, target


def daily_report(batches: Sequence[Sequence[str]], *, output: Path, markdown: bool, overwrite: bool) -> None:
    inputs = []
    daily: dict[date, list[object]] = {}
    for date_text, json_file, detail_file in batches:
        json_path, detail_path = Path(json_file), Path(detail_file)
        try:
            day = parse_date(date_text)
        except ValueError as error:
            raise ValueError(f"{json_path}: --day {date_text!r}: {error}") from error
        if day in daily:
            raise ValueError(f"{json_path}: duplicate batch date {day}; supply one --day per batch date")
        report, target = _read_json(json_path)
        names, records = _read_details(detail_path, report)
        start, end = _window_times(detail_path, report, names, records)
        plan = report["plan"]
        daily[day] = [day.isoformat(), plan["batch_size"], f"{100 * report['coverage']:.2f}", start, end,
                      os.path.relpath(detail_path, output.parent), target, plan["rank"],
                      ", ".join(map(str, plan["windows"]))]
        inputs.extend((json_path, detail_path))

    write_report(output, _HEADERS, (daily[day] for day in sorted(daily)), inputs, markdown=markdown,
                 overwrite=overwrite, preamble=("Coverage uses the audited cutoff for each batch.",),
                 link_columns=(5,))
    days = "day" if len(daily) == 1 else "days"
    print(f"Summarized {len(daily)} {days} of audited coverage.")
    print(f"Wrote {output}.")
