"""Describe how often issued intervals contained the observed values."""

from collections import defaultdict
from decimal import Context, Decimal, DecimalException
from pathlib import Path

from .cli import _BatchRecord, _BatchRecords, _append_headers, _csv_values, _interval_context, _one_line
from .report_io import parse_date, parse_timestamp, write_report


def _read_issued_records(batch: Path, numeric_columns: tuple[str, ...], text_columns: tuple[str, ...]) -> _BatchRecords:
    records = _BatchRecords(None, True)
    try:
        with batch.open(encoding="utf-8-sig", newline="") as file:
            for _ in _csv_values(batch, file, numeric_columns, records=records, text_columns=text_columns):
                pass
    except UnicodeError as error:
        raise ValueError(f"{batch}: cannot read the CSV as UTF-8; export it as UTF-8 CSV") from error
    return records


def _check_limits(record: _BatchRecord, upper: str) -> None:
    _, low, high = record.values
    if low > high:
        raise ValueError(f"{record.location}, column {upper!r}: upper limit is below the lower limit; "
                         "correct the limits or swap the selected columns")


def _outside_interval(record: _BatchRecord, actual: str, context: Context) -> tuple[str, Decimal]:
    value, low, high = record.values
    try:
        if value < low:
            return "Below lower limit", context.subtract(low, value)
        if value > high:
            return "Above upper limit", context.subtract(value, high)
    except DecimalException as error:
        raise ValueError(f"{record.location}, column {actual!r}: amount outside the interval exceeds the "
                         "exact decimal range; rescale the actual and both limits to a shared unit") from error
    return "Covered", Decimal(0)


def _unit_label(unit: str) -> str:
    unit = unit.strip()
    if not unit or not unit.isprintable():
        raise ValueError("--unit needs a unit such as MW")
    return unit


def review_intervals(
    batch: Path, numeric_columns: tuple[str, str, str], time_column: str, model_column: str, unit: str,
    *, output: Path, markdown: bool, overwrite: bool,
) -> None:
    unit = _unit_label(unit)
    actual, lower, upper = (column.strip().casefold() for column in numeric_columns)
    time_name, model_name = time_column.strip().casefold(), model_column.strip().casefold()
    records = _read_issued_records(batch, (actual, lower, upper), (time_name, model_name))

    names = [field.strip().casefold() for field in records.header]
    time_index, model_index = names.index(time_name), names.index(model_name)
    counts = {"Covered": 0, "Below lower limit": 0, "Above upper limit": 0}
    context = _interval_context()
    largest = Decimal(0)
    largest_description = "none"
    include_review_time = False
    rows = []
    for record in records.rows:
        _check_limits(record, upper)
        source_time = record.fields[time_index].strip()
        try:
            timestamp = parse_timestamp(source_time)
        except ValueError as error:
            raise ValueError(f"{record.location}, column {time_name!r}: {error}") from error
        # Minute-precision ISO times already show the same time without the trailing zero seconds.
        minute_time = timestamp[:-4] + "Z" if timestamp.endswith(":00Z") else timestamp.removesuffix(":00")
        include_review_time |= source_time not in (timestamp, minute_time)
        direction, amount = _outside_interval(record, actual, context)
        if amount > largest:
            largest = amount
            below = direction == "Below lower limit"
            limit = "the lower limit" if below else "the upper limit"
            side = "below" if below else "above"
            model = _one_line(record.fields[model_index])
            largest_description = f"{amount} {unit} {side} {limit} at {timestamp} (model {model})"
        counts[direction] += 1
        rows.append((timestamp, direction, amount))

    n, covered = len(rows), counts["Covered"]
    summary = (
        f"Original interval coverage: {covered / n:.1%} ({covered}/{n} covered).",
        f"Outside the interval: {counts['Below lower limit']} below, {counts['Above upper limit']} above.",
        f"Largest miss: {largest_description}.",
    )
    columns = [index for index in range(len(names)) if any(record.fields[index].strip() for record in records.rows)]
    preamble = list(summary)
    if markdown:
        numeric_indices = {names.index(name) for name in (actual, lower, upper)} - {time_index, model_index}
        columns = [index for index in columns if index not in numeric_indices]
        actual_label, lower_label, upper_label, time_label, model_label = (
            _one_line(records.header[names.index(name)]) for name in (actual, lower, upper, time_name, model_name)
        )
        preamble.append(f"Endpoints count as covered. Columns used: actual '{actual_label}', lower '{lower_label}', "
                        f"upper '{upper_label}', time '{time_label}', model '{model_label}'.")
        shared = []
        table_columns = []
        for index in columns:
            value = records.rows[0].fields[index]
            if (index != time_index and (n > 1 or index == model_index)
                    and all(record.fields[index] == value for record in records.rows)):
                shared.append(f"{_one_line(records.header[index])} = {_one_line(value)}")
            else:
                table_columns.append(index)
        columns = table_columns
        if shared:
            preamble.append("Shared input fields are " + ", ".join(shared) + ".")

    appended = ("Direction", f"Amount outside interval ({unit})")
    if include_review_time:
        appended = ("Review time", *appended)
    header = _append_headers([records.header[index] for index in columns], appended)
    export_rows = (
        [*(record.fields[index] for index in columns), *(row if include_review_time else row[1:])]
        for record, row in zip(records.rows, rows)
    )
    write_report(output, header, export_rows, [batch], markdown=markdown, overwrite=overwrite, preamble=preamble)
    print(*summary, f"Wrote {output}.", sep="\n")


def summarize_intervals(
    batch: Path, numeric_columns: tuple[str, str, str], group_by: str, id_column: str, unit: str,
    *, output: Path, markdown: bool, overwrite: bool,
) -> None:
    unit = _unit_label(unit)
    actual, lower, upper = (column.strip().casefold() for column in numeric_columns)
    groups = tuple(column.strip().casefold() for column in group_by.split(","))
    if not all(groups):
        raise ValueError("--group-by needs a comma-separated list starting with the operating date column")
    if len(set(groups)) != len(groups):
        raise ValueError("--group-by needs distinct columns; list each column once")
    id_name = id_column.strip().casefold()
    records = _read_issued_records(batch, (actual, lower, upper), (*groups, id_name))

    labels = [field.strip() for field in records.header]
    indices = {label.casefold(): index for index, label in enumerate(labels)}
    day_index, *group_indices = (indices[name] for name in groups)
    id_index = indices[id_name]
    grouped: dict[tuple[str, ...], list[tuple[str, Decimal, str]]] = defaultdict(list)
    context = _interval_context()
    for record in records.rows:
        try:
            day = parse_date(record.fields[day_index]).isoformat()
        except ValueError as error:
            raise ValueError(f"{record.location}, column {groups[0]!r}: {error}") from error
        _check_limits(record, upper)
        direction, amount = _outside_interval(record, actual, context)
        key = (day, *(record.fields[index] for index in group_indices))
        grouped[key].append((direction, amount, record.fields[id_index]))

    group_labels = [labels[day_index], *(labels[index] for index in group_indices)]
    included = list(range(len(group_labels)))
    shared = []
    if markdown:
        for index in range(1, len(group_labels)):
            values = {key[index] for key in grouped}
            if len(values) == 1:
                included.remove(index)
                shared.append(f"{_one_line(group_labels[index])} = {_one_line(next(iter(values)))}")

    headings = ["Hours covered"] if markdown else ["Hours covered", "Total hours", "Coverage (%)"]
    headings.extend(("Below lower limit", "Above upper limit"))
    rows = []
    covered_forecasts = 0
    for key, hours in grouped.items():
        total = len(hours)
        below = sum(direction == "Below lower limit" for direction, _, _ in hours)
        above = sum(direction == "Above upper limit" for direction, _, _ in hours)
        covered = total - below - above
        covered_forecasts += covered
        coverage = f"{covered / total:.2%}"
        coverage_fields = [f"{covered}/{total} ({coverage})"] if markdown else [covered, total, coverage[:-1]]
        direction, largest, record_key = max(hours, key=lambda hour: hour[1])
        miss_fields = ["", ""]
        if largest:
            side = "below" if direction == "Below lower limit" else "above"
            miss_fields = [f"{largest} {side}" if markdown else largest, record_key]
        rows.append([*(key[index] for index in included), *coverage_fields, below, above, *miss_fields])

    total_forecasts = len(records.rows)
    if covered_forecasts < total_forecasts:
        headings.extend((f"Largest miss ({unit})", f"Largest miss record key ({labels[id_index]})"))
    else:
        rows = [row[:-2] for row in rows]

    group_count = len(grouped)
    group_label = "group" if group_count == 1 else "groups"
    forecast_label = "forecast" if total_forecasts == 1 else "forecasts"
    summary = (f"Original interval coverage: {covered_forecasts / total_forecasts:.1%} "
               f"({covered_forecasts}/{total_forecasts} {forecast_label}) across {group_count} {group_label}.")
    actual_label, lower_label, upper_label = (_one_line(labels[indices[name]]) for name in (actual, lower, upper))
    preamble = [summary, f"Source file is {_one_line(batch.name)}. Endpoints count as covered.",
                f"Columns for actual, lower limit, and upper limit are {actual_label}, {lower_label}, and {upper_label}."]
    if shared:
        preamble.append("Shared group keys are " + ", ".join(shared) + ".")
    header = _append_headers([group_labels[index] for index in included], headings)
    write_report(output, header, rows, [batch], markdown=markdown, overwrite=overwrite, preamble=preamble)
    print(summary, f"Wrote {output}.", sep="\n")
