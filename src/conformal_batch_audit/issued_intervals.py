"""Describe how often issued intervals contained the observed values."""

from collections import defaultdict
from datetime import date, datetime, timedelta
from decimal import Context, Decimal, DecimalException
from pathlib import Path
from typing import Optional

from .cli import _BatchRecord, _BatchRecords, _append_headers, _csv_values, _interval_context, _one_line
from .report_io import parse_date, parse_target_time, parse_timestamp, write_report


_MODEL_COLUMN = "model_version"
_MODEL_ALIASES = ("model version", "model")
_DAY_FIRST_SETTING = "Slash dates with the year last use day/month/year."
_DECIMAL_COMMA_SETTING = "Input uses semicolon separators and decimal commas."


def _read_issued_records(
    batch: Path, numeric_columns: tuple[str, ...], text_columns: tuple[str, ...], *, allow_empty: bool = False,
    missing_columns_hint: str = "", decimal_comma_csv: bool = False,
) -> _BatchRecords:
    if numeric_columns:
        missing_columns_hint = (" Select custom numeric headers with --actual-column, --lower-column, and "
                                "--upper-column. Quote names with spaces." + missing_columns_hint)
    records = _BatchRecords(None, True)
    try:
        with batch.open(encoding="utf-8-sig", newline="") as file:
            for _ in _csv_values(batch, file, numeric_columns, records=records,
                                 text_columns=text_columns, missing_columns_hint=missing_columns_hint,
                                 allow_empty=allow_empty, decimal_comma_csv=decimal_comma_csv):
                pass
    except UnicodeError as error:
        raise ValueError(f"{batch}: cannot read the CSV as UTF-8; export it as UTF-8 CSV") from error
    return records


def _default_model_index(
    batch: Path, records: _BatchRecords, indices: dict[str, int], conflict_hint: str,
    *, excluded: tuple[Optional[str], ...],
) -> Optional[int]:
    available = {name: position for name, position in indices.items() if name not in excluded}
    index = available.get(_MODEL_COLUMN)
    if index is None:
        aliases = [position for name, position in available.items() if " ".join(name.split()) in _MODEL_ALIASES]
        if not aliases:
            return None
        if len(aliases) > 1:
            columns = ", ".join(f"{alias + 1} ({_one_line(records.header[alias])!r})" for alias in aliases)
            raise ValueError(f"{batch}: line {records.header_line}, columns {columns}: "
                             f"multiple headers match model_version. {conflict_hint}")
        index = aliases[0]
    for record in records.rows:
        if not record.fields[index].strip():
            name = records.header[index].strip().casefold()
            raise ValueError(f"{record.location}, column {name!r}: missing value; enter a value for this row")
    return index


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
    batch: Path, numeric_columns: tuple[str, str, str], time_column: str, model_column: Optional[str], unit: str,
    *, output: Path, markdown: bool, overwrite: bool, day_first: bool = False, decimal_comma_csv: bool = False,
    misses_only: bool = False,
) -> None:
    unit = _unit_label(unit)
    actual, lower, upper = (column.strip().casefold() for column in numeric_columns)
    time_name = time_column.strip().casefold()
    model_name = model_column.strip().casefold() if model_column is not None else None
    text_columns = (time_name,) if model_name is None else (time_name, model_name)
    records = _read_issued_records(
        batch, (actual, lower, upper), text_columns,
        missing_columns_hint=" Select custom time and version headers with --time-column and --model-column.",
        decimal_comma_csv=decimal_comma_csv,
    )

    names = [field.strip().casefold() for field in records.header]
    indices = {name: index for index, name in enumerate(names)}
    time_index = indices[time_name]
    if model_name is None:
        model_index = _default_model_index(
            batch, records, indices, "Use --model-column with one of these headers.",
            excluded=(actual, lower, upper, time_name),
        )
    else:
        model_index = indices[model_name]
    model_label = _one_line(records.header[model_index]) if model_index is not None else None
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
            timestamp = parse_timestamp(source_time, day_first=day_first)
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
            largest_description = f"{amount} {unit} {side} {limit} at {timestamp}"
            if model_index is not None:
                largest_description += f" (model {_one_line(record.fields[model_index])})"
        counts[direction] += 1
        rows.append((timestamp, direction, amount))

    n, covered = len(rows), counts["Covered"]
    summary = (
        f"Original interval coverage: {covered / n:.1%} ({covered}/{n} covered).",
        f"Outside the interval: {counts['Below lower limit']} below, {counts['Above upper limit']} above.",
        f"Largest miss: {largest_description}.",
    )
    columns = [index for index in range(len(names)) if any(record.fields[index].strip() for record in records.rows)]
    settings = [_DAY_FIRST_SETTING] if day_first else []
    if decimal_comma_csv:
        settings.append(_DECIMAL_COMMA_SETTING)
    if misses_only:
        settings.append(f"Miss rows in report: {n - covered}.")
    preamble = [*summary, *settings]
    if markdown:
        numeric_indices = {indices[name] for name in (actual, lower, upper)} - {time_index, model_index}
        columns = [index for index in columns if index not in numeric_indices]
        actual_label, lower_label, upper_label, time_label = (
            _one_line(records.header[indices[name]]) for name in (actual, lower, upper, time_name)
        )
        model_mapping = f", model '{model_label}'" if model_label is not None else ""
        preamble.append(f"Endpoints count as covered. Columns used: actual '{actual_label}', lower '{lower_label}', "
                        f"upper '{upper_label}', time '{time_label}'{model_mapping}.")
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
        if not misses_only or row[1] != "Covered"
    )
    write_report(output, header, export_rows, [batch], markdown=markdown, overwrite=overwrite, preamble=preamble)
    print(*summary, f"Model column: {model_label or 'none'}.", *settings, f"Wrote {output}.", sep="\n")


def _longest_miss_run(
    targets: dict[datetime, tuple[str, str]], interval: timedelta,
) -> tuple[int, str, str, str]:
    best = (0, "", "", "")
    previous_time = None
    previous_direction = "Covered"
    length = 0
    first_key = ""
    for target, (direction, record_key) in sorted(targets.items()):
        if direction == "Covered":
            length = 0
        elif direction == previous_direction and previous_time is not None and target - previous_time == interval:
            length += 1
        else:
            length, first_key = 1, record_key
        if length > best[0]:
            best = (length, direction, first_key, record_key)
        previous_time, previous_direction = target, direction
    return best


def summarize_intervals(
    batch: Path, numeric_columns: tuple[str, str, str], group_by: str, id_column: str, unit: str,
    *, output: Path, markdown: bool, overwrite: bool, time_column: Optional[str] = None,
    interval_minutes: Optional[int] = None, day_first: bool = False, by_week: bool = False,
    decimal_comma_csv: bool = False, include_miss_rate: bool = False,
) -> None:
    unit = _unit_label(unit)
    if (time_column is None) != (interval_minutes is None):
        raise ValueError("--time-column and --interval-minutes must be supplied together")
    interval = None
    if interval_minutes is not None:
        if interval_minutes <= 0:
            raise ValueError("--interval-minutes must be a positive whole number of minutes")
        try:
            interval = timedelta(minutes=interval_minutes)
        except OverflowError as error:
            raise ValueError("--interval-minutes is too large; enter the sampling interval in minutes") from error
    actual, lower, upper = (column.strip().casefold() for column in numeric_columns)
    groups = tuple(column.strip().casefold() for column in group_by.split(","))
    if not all(groups):
        raise ValueError("--group-by needs a comma-separated list starting with the operating date column")
    if len(set(groups)) != len(groups):
        raise ValueError("--group-by needs distinct columns; list each column once")
    id_name = id_column.strip().casefold()
    time_name = time_column.strip().casefold() if time_column is not None else None
    optional_model = _MODEL_COLUMN in groups[1:]
    required_groups = tuple(name for name in groups if name != _MODEL_COLUMN) if optional_model else groups
    text_columns = (*required_groups, id_name) if time_name is None else (*required_groups, id_name, time_name)
    records = _read_issued_records(batch, (actual, lower, upper), text_columns, decimal_comma_csv=decimal_comma_csv)

    labels = [field.strip() for field in records.header]
    indices = {label.casefold(): index for index, label in enumerate(labels)}
    settings = []
    if optional_model:
        model_index = _default_model_index(
            batch, records, indices, "Replace model_version in --group-by with the desired header.",
            excluded=(actual, lower, upper, groups[0], time_name),
        )
        if model_index is None:
            groups = required_groups
            settings.append("Model column: none.")
        else:
            model_name = labels[model_index].casefold()
            if model_name in required_groups:
                label = _one_line(labels[model_index])
                raise ValueError(f"{batch}: line {records.header_line}, column {model_index + 1} ({label!r}): "
                                 "--group-by selects this column twice. Remove model_version from --group-by "
                                 "to use this header once, or replace it with a different header.")
            groups = tuple(model_name if name == _MODEL_COLUMN else name for name in groups)
            settings.append(f"Model column: {_one_line(labels[model_index])}.")
    day_index, *group_indices = (indices[name] for name in groups)
    id_index = indices[id_name]
    time_index = indices[time_name] if time_name is not None else None
    grouped: dict[tuple[str, ...], list[tuple[str, Decimal, str]]] = defaultdict(list)
    targets_by_group: dict[tuple[str, ...], dict[datetime, tuple[str, str]]] = defaultdict(dict)
    context = _interval_context()
    for record in records.rows:
        source_day = record.fields[day_index]
        try:
            if by_week:
                timestamp = parse_timestamp(source_day, day_first=day_first, normalize_to_utc=False)
                day = date.fromisoformat(timestamp.partition("T")[0])
                day -= timedelta(days=day.weekday())
            else:
                day = parse_date(source_day, day_first=day_first)
        except ValueError as error:
            raise ValueError(f"{record.location}, column {groups[0]!r}: {error}") from error
        _check_limits(record, upper)
        direction, amount = _outside_interval(record, actual, context)
        key = (day.isoformat(), *(record.fields[index] for index in group_indices))
        record_key = record.fields[id_index]
        if time_index is not None:
            try:
                target = parse_target_time(record.fields[time_index], day_first=day_first)
            except ValueError as error:
                raise ValueError(f"{record.location}, column {time_name!r}: {error}") from error
            targets = targets_by_group[key]
            if targets and ((target.tzinfo is None) != (next(iter(targets)).tzinfo is None)):
                raise ValueError(f"{record.location}, column {time_name!r}: mixed local and offset times in a group; "
                                 "use offsets for all times in the group or use local times throughout")
            if target in targets:
                raise ValueError(f"{record.location}, column {time_name!r}: duplicate target time in a group; "
                                 "keep one row per target time or add the column that distinguishes the rows to --group-by")
            targets[target] = (direction, record_key)
        grouped[key].append((direction, amount, record_key))

    day_label = labels[day_index]
    other_labels = [labels[index] for index in group_indices]
    if by_week:
        settings.append(f"Weeks start on Monday, using {_one_line(day_label)}.")
        day_label = _append_headers(other_labels, ("Week starting",))[-1]
    group_labels = [day_label, *other_labels]
    included = list(range(len(group_labels)))
    shared = []
    if markdown:
        for index in range(1, len(group_labels)):
            values = {key[index] for key in grouped}
            if len(values) == 1:
                included.remove(index)
                shared.append(f"{_one_line(group_labels[index])} = {_one_line(next(iter(values)))}")

    if by_week or interval is not None:
        covered_label, total_label = "Forecasts covered", "Total forecasts"
    else:
        covered_label, total_label = "Hours covered", "Total hours"
    headings = [covered_label] if markdown else [covered_label, total_label, "Coverage (%)"]
    if include_miss_rate:
        headings.append("Miss rate" if markdown else "Miss rate (%)")
    headings.extend(("Below lower limit", "Above upper limit"))
    rows = []
    run_fields = []
    covered_forecasts = 0
    for key, forecasts in grouped.items():
        total = len(forecasts)
        below = sum(direction == "Below lower limit" for direction, _, _ in forecasts)
        above = sum(direction == "Above upper limit" for direction, _, _ in forecasts)
        misses = below + above
        covered = total - misses
        covered_forecasts += covered
        coverage = f"{covered / total:.2%}"
        coverage_fields = [f"{covered}/{total} ({coverage})"] if markdown else [covered, total, coverage[:-1]]
        if include_miss_rate:
            miss_rate = f"{misses / total:.2%}"
            coverage_fields.append(miss_rate if markdown else miss_rate[:-1])
        direction, largest, record_key = max(forecasts, key=lambda forecast: forecast[1])
        miss_fields = ["", ""]
        if largest:
            side = "below" if direction == "Below lower limit" else "above"
            signed = largest.copy_negate() if side == "below" else largest
            miss_fields = [f"{largest} {side}" if markdown else signed, record_key]
        rows.append([*(key[index] for index in included), *coverage_fields, below, above, *miss_fields])
        if interval is not None and interval_minutes is not None:
            length, run_direction, first_key, last_key = _longest_miss_run(targets_by_group[key], interval)
            minutes = length * interval_minutes
            if not length:
                run_fields.append([""] * (3 if markdown else 4))
            elif markdown:
                duration = f"{minutes // 60} h" if minutes % 60 == 0 else f"{minutes} min"
                side = run_direction.split()[0].lower()
                run_fields.append([f"{duration} {side}", first_key, last_key])
            else:
                run_fields.append([minutes, run_direction, first_key, last_key])

    total_forecasts = len(records.rows)
    if covered_forecasts < total_forecasts:
        miss_label = f"Largest miss ({unit})" if markdown else f"Largest miss ({unit}, negative below, positive above)"
        headings.extend((miss_label, f"Largest miss record key ({labels[id_index]})"))
        if interval is not None:
            headings.extend(("Longest miss run",) if markdown else ("Longest miss run (minutes)", "Run direction"))
            headings.extend((f"First run key ({labels[id_index]})", f"Last run key ({labels[id_index]})"))
            rows = [row + run for row, run in zip(rows, run_fields)]
    else:
        rows = [row[:-2] for row in rows]

    group_count = len(grouped)
    group_label = "group" if group_count == 1 else "groups"
    forecast_label = "forecast" if total_forecasts == 1 else "forecasts"
    summary = [f"Original interval coverage: {covered_forecasts / total_forecasts:.1%} "
               f"({covered_forecasts}/{total_forecasts} {forecast_label}) across {group_count} {group_label}."]
    if include_miss_rate:
        missed_forecasts = total_forecasts - covered_forecasts
        summary.append(f"Overall miss rate: {missed_forecasts / total_forecasts:.2%} "
                       f"({missed_forecasts}/{total_forecasts} {forecast_label}).")
    actual_label, lower_label, upper_label = (_one_line(labels[indices[name]]) for name in (actual, lower, upper))
    preamble = [*summary, f"Source file is {_one_line(batch.name)}. Endpoints count as covered.",
                f"Columns for actual, lower limit, and upper limit are {actual_label}, {lower_label}, and {upper_label}."]
    if day_first:
        settings.append(_DAY_FIRST_SETTING)
    if decimal_comma_csv:
        settings.append(_DECIMAL_COMMA_SETTING)
    if time_index is not None:
        settings.append(f"Sampling interval is {interval_minutes} minutes using {_one_line(labels[time_index])}.")
    preamble.extend(settings)
    if shared:
        preamble.append("Shared group keys are " + ", ".join(shared) + ".")
    header = _append_headers([group_labels[index] for index in included], headings)
    write_report(output, header, rows, [batch], markdown=markdown, overwrite=overwrite, preamble=preamble)
    print(*summary, *settings, f"Wrote {output}.", sep="\n")
