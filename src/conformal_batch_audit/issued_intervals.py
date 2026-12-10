"""Describe how often issued intervals contained the observed values."""

from decimal import Decimal, DecimalException
from pathlib import Path

from .cli import _BatchRecords, _append_headers, _csv_values, _interval_context, _one_line
from .report_io import parse_timestamp, write_report


def review_intervals(
    batch: Path, numeric_columns: tuple[str, str, str], time_column: str, model_column: str, unit: str,
    *, output: Path, markdown: bool, overwrite: bool,
) -> None:
    unit = unit.strip()
    if not unit or not unit.isprintable():
        raise ValueError("--unit needs a unit such as MW")
    actual, lower, upper = (column.strip().casefold() for column in numeric_columns)
    time_name, model_name = time_column.strip().casefold(), model_column.strip().casefold()
    records = _BatchRecords(None, True)
    try:
        with batch.open(encoding="utf-8-sig", newline="") as file:
            for _ in _csv_values(batch, file, (actual, lower, upper), records=records,
                                 text_columns=(time_name, model_name)):
                pass
    except UnicodeError as error:
        raise ValueError(f"{batch}: cannot read the CSV as UTF-8; export it as UTF-8 CSV") from error

    names = [field.strip().casefold() for field in records.header]
    time_index, model_index = names.index(time_name), names.index(model_name)
    counts = {"Covered": 0, "Below lower limit": 0, "Above upper limit": 0}
    context = _interval_context()
    largest = Decimal(0)
    largest_description = "none"
    rows = []
    for record in records.rows:
        value, low, high = record.values
        if low > high:
            raise ValueError(f"{record.location}, column {upper!r}: upper limit is below the lower limit; "
                             "correct the limits or swap the selected columns")
        try:
            timestamp = parse_timestamp(record.fields[time_index])
        except ValueError as error:
            raise ValueError(f"{record.location}, column {time_name!r}: {error}") from error
        try:
            if value < low:
                direction, amount = "Below lower limit", context.subtract(low, value)
            elif value > high:
                direction, amount = "Above upper limit", context.subtract(value, high)
            else:
                direction, amount = "Covered", Decimal(0)
        except DecimalException as error:
            raise ValueError(f"{record.location}, column {actual!r}: amount outside the interval exceeds the "
                             "exact decimal range; rescale the actual and both limits to a shared unit") from error
        if amount > largest:
            largest = amount
            limit = "the lower limit" if value < low else "the upper limit"
            side = "below" if value < low else "above"
            model = _one_line(record.fields[model_index])
            largest_description = f"{amount} {unit} {side} {limit} at {timestamp} (model {model})"
        counts[direction] += 1
        rows.append([*record.fields, timestamp, direction, amount, unit])

    n, covered = len(rows), counts["Covered"]
    actual_label, lower_label, upper_label, time_label, model_label = (
        _one_line(records.header[names.index(name)]) for name in (actual, lower, upper, time_name, model_name)
    )
    summary = (
        f"Original interval coverage: {covered / n:.1%} ({covered}/{n} covered).",
        f"Outside the interval: {counts['Below lower limit']} below, {counts['Above upper limit']} above.",
        f"Largest miss: {largest_description}.",
        f"Unit: {unit}. Endpoints count as covered. Columns used: actual '{actual_label}', lower '{lower_label}', "
        f"upper '{upper_label}', time '{time_label}', model '{model_label}'.",
    )
    header = _append_headers(records.header, ("Review time", "Direction", "Amount outside interval", "Unit"))
    write_report(output, header, rows, [batch], markdown=markdown, overwrite=overwrite, preamble=summary)
    print(*summary, f"Wrote {output}.", sep="\n")
