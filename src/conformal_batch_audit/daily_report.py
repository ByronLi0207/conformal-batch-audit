"""Collect one or more daily audit reports and link their row details."""

from datetime import date
import json
import os
from pathlib import Path
from typing import Optional, Sequence

from .cli import _INTERVAL_MISS_COLUMNS, _MISS_COLUMNS, _append_headers, _csv_rows, parse_coverage
from .report_io import parse_date, parse_timestamp, write_report


_CSV_COLUMNS = ("Batch date", "Rows", "Audited coverage (%)", "Strongest window start (UTC)",
                "Strongest window end (UTC)", "Detail file")
_MARKDOWN_COLUMNS = ("Batch date", "Audit decision", "Audited coverage", "Strongest window (UTC)", "Detail file")
_PLAN_NOTES = {
    "Target coverage (%)": "Target coverage is {}%.",
    "Cutoff rank": "Cutoff rank is {}.",
    "Windows (rows)": "Window widths are {} rows.",
}
_TIME_COLUMNS = ("target_hour_utc", "timestamp", "time")


def _read_details(path: Path, report: dict) -> tuple[list[str], list[tuple[int, list[str]]]]:
    plan = report["plan"]
    layouts: tuple[tuple[str, ...], ...] = (_MISS_COLUMNS,)
    if plan.get("input_format") == "intervals":
        layouts = (_INTERVAL_MISS_COLUMNS, (*_INTERVAL_MISS_COLUMNS, "actual_y"))
    expected_misses = set(report["miss_positions"])
    with path.open(encoding="utf-8-sig", newline="") as file:
        rows = _csv_rows(path, file, preserve_padding=True)
        header_line, _, header = next(rows, (1, [], []))
        for appended in layouts:
            original = header[:-len(appended)]
            if original and header == _append_headers(original, appended):
                break
        else:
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


def _window_times(path: Path, report: dict, names: list[str], records: list[tuple[int, list[str]]],
                  *, time_column: Optional[str] = None) -> tuple[str, str]:
    if time_column is not None:
        matches = names.count(time_column)
        if matches != 1:
            problem = "missing from" if not matches else "repeated in"
            raise ValueError(f"{path}: column {time_column!r} is {problem} the detail header; "
                             "select a unique original column with --time-column")
    if report["strongest_window"] is None:
        return "", ""
    start, end, _ = report["strongest_window"]
    first, last = records[start - 1], records[end - 1]
    columns = [time_column] if time_column is not None else [name for name in _TIME_COLUMNS if name in names]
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
        if time_column is None:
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


def _read_json(path: Path) -> tuple[dict, str, bool]:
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
        alert = report.get("alert", report.get("product_alert"))
        if type(alert) is not bool:
            raise ValueError("missing or invalid audit decision")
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
    return report, target, alert


def daily_report(batches: Sequence[Sequence[str]], *, output: Path, markdown: bool, overwrite: bool,
                 time_column: Optional[str] = None, labeled: bool = False) -> None:
    if time_column is not None:
        time_column = time_column.strip().casefold()
        if not time_column:
            raise ValueError("--time-column needs a nonempty original column name from the detail CSV header")
    inputs = []
    seen: set[tuple[date, str]] = set()
    batch_files: set[tuple[date, int, int]] = set()
    rows = []
    alerts = 0
    date_option = "--batch" if labeled else "--day"
    for batch in batches:
        if labeled:
            date_text, label, json_file, detail_file = batch
            label = label.strip()
            if not label:
                raise ValueError("--batch needs a nonempty label")
        else:
            date_text, json_file, detail_file = batch
            label = ""
        json_path, detail_path = Path(json_file), Path(detail_file)
        try:
            day = parse_date(date_text)
        except ValueError as error:
            raise ValueError(f"{json_path}: {date_option} {date_text!r}: {error}") from error
        key = day, label.casefold()
        if key in seen:
            if labeled:
                raise ValueError(f"{json_path}: duplicate batch label {label!r} for {day}; "
                                 "supply a unique label per batch date")
            raise ValueError(f"{json_path}: duplicate batch date {day}; supply one --day per batch date")
        if labeled:
            for source in (json_path, detail_path):
                info = source.stat()
                file_key = day, info.st_dev, info.st_ino
                if file_key in batch_files:
                    raise ValueError(f"{source}: audit file already used for {day}; "
                                     "supply a separate JSON and detail CSV for each batch")
                batch_files.add(file_key)
        report, target, alert = _read_json(json_path)
        names, records = _read_details(detail_path, report)
        start, end = _window_times(detail_path, report, names, records, time_column=time_column)
        plan = report["plan"]
        size = plan["batch_size"]
        coverage = f"{100 * report['coverage']:.2f}"
        detail = os.path.relpath(detail_path, output.parent)
        settings = (target, plan["rank"], ", ".join(map(str, plan["windows"])))
        decision = "Alert" if alert else "No alert"
        row_start = (day.isoformat(), label) if labeled else (day.isoformat(),)
        if markdown:
            covered = f"{size - report['miss_count']}/{size} ({coverage}%)"
            window = f"{start} to {end}" if start else ""
            rows.append((*row_start, decision, covered, window, Path(detail).as_posix(), *settings))
        else:
            rows.append((*row_start, size, coverage, start, end, detail, *settings, decision))
        inputs.extend((json_path, detail_path))
        seen.add(key)
        alerts += int(alert)

    columns = (*_MARKDOWN_COLUMNS, *_PLAN_NOTES) if markdown else (*_CSV_COLUMNS, *_PLAN_NOTES, "Audit decision")
    if labeled:
        columns = (columns[0], "Batch label", *columns[1:])
    included = []
    notes = []
    for index, (name, values) in enumerate(zip(columns, zip(*rows))):
        if all(value == "" for value in values):
            continue
        if markdown and name in _PLAN_NOTES and len(set(values)) == 1:
            notes.append(_PLAN_NOTES[name].format(values[0]))
        else:
            included.append(index)

    headers = [columns[index] for index in included]
    preamble = ["Coverage uses the audited cutoff for each batch."]
    if notes:
        preamble.append(" ".join(notes))
    links = (headers.index("Detail file"),) if markdown else ()
    write_report(output, headers, ([row[index] for index in included] for row in rows), inputs,
                 markdown=markdown, overwrite=overwrite, preamble=preamble, link_columns=links)

    singular, plural = ("batch", "batches") if labeled else ("day", "days")
    item_label = singular if len(rows) == 1 else plural
    alert_label = "alert" if alerts == 1 else "alerts"
    print(f"Summarized {len(rows)} {item_label} of audited coverage ({alerts} {alert_label}).")
    print(f"Wrote {output}.")
