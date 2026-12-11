"""Compare issued intervals on matched targets from two model versions."""

from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime
from decimal import Context, Decimal, DecimalException, MAX_EMAX, MIN_EMIN
from pathlib import Path
import re
from typing import Optional

from .cli import _BatchRecord, _interval_context, _one_line, parse_coverage
from .issued_intervals import _check_limits, _read_issued_records, _unit_label
from .report_io import parse_target_time, write_report


_CLOCK = r"([01][0-9]|2[0-3]):([0-5][0-9])"


@dataclass
class _Totals:
    count: int = 0
    covered: int = 0
    width: Decimal = Decimal(0)

    def add(self, covered: bool, width: Decimal, context: Context) -> None:
        self.count += 1
        self.covered += covered
        self.width = context.add(self.width, width)

    def mean_width(self, context: Context) -> str:
        mean = context.normalize(context.divide(self.width, self.count))
        return format(mean, "f") if -6 <= mean.adjusted() < 12 else str(mean)


def _peak_settings(peak_hours: Optional[str], utc_offset: Optional[str]) -> tuple[int, int, int]:
    if peak_hours is None:
        if utc_offset is not None:
            raise ValueError("--utc-offset needs --peak-hours; supply both options or drop the offset")
        return 0, 0, 0
    hours = re.fullmatch(fr"{_CLOCK}-{_CLOCK}", peak_hours)
    if hours is None:
        raise ValueError("--peak-hours needs two 24-hour times such as 16:00-21:00")
    start_hour, start_minute, end_hour, end_minute = map(int, hours.groups())
    start, end = start_hour * 60 + start_minute, end_hour * 60 + end_minute
    if start == end:
        raise ValueError("--peak-hours needs different start and end times; omit it for all hours")
    if utc_offset is None:
        return start, end, 0
    offset = re.fullmatch(fr"([+-]){_CLOCK}", utc_offset)
    if offset is None:
        raise ValueError("--utc-offset needs a signed offset such as --utc-offset=-07:00")
    sign, hour, minute = offset.groups()
    minutes = int(hour) * 60 + int(minute)
    return start, end, -minutes if sign == "-" else minutes


def _pair_details(
    pairs: dict[tuple[str, datetime], dict[str, _BatchRecord]], versions: list[str], id_index: int,
    unpaired: int,
) -> tuple[list[str], list[list[str]]]:
    header = ["Feeder ID", "Target time"]
    key_columns = [any(version in pair for pair in pairs.values()) for version in versions]
    for number, (version, has_keys) in enumerate(zip(versions, key_columns), start=1):
        if has_keys:
            header.append(f"Forecast key {number}")
        header.append(f"Result for {version}")
    if unpaired:
        header.append("Missing version")

    rows = []
    for (feeder, target), pair in sorted(pairs.items()):
        row = [feeder, target.isoformat().replace("+00:00", "Z")]
        missing_version = ""
        for version, has_keys in zip(versions, key_columns):
            record = pair.get(version)
            if has_keys:
                row.append(record.fields[id_index] if record is not None else "")
            if record is None:
                result = "No forecast"
                missing_version = version
            else:
                value, low, high = record.values
                if value < low:
                    result = "Below lower limit"
                elif value > high:
                    result = "Above upper limit"
                else:
                    result = "Covered"
            row.append(result)
        if unpaired:
            row.append(missing_version)
        rows.append(row)
    return header, rows


def compare_intervals(
    batch: Path, numeric_columns: tuple[str, str, str], feeder_column: str, model_column: str,
    time_column: str, unit: str, *, coverage: str, peak_hours: Optional[str], utc_offset: Optional[str],
    output: Path, markdown: bool, overwrite: bool, id_column: Optional[str] = None,
) -> None:
    unit = _unit_label(unit)
    nominal = float(parse_coverage(coverage)) * 100
    start, end, offset = _peak_settings(peak_hours, utc_offset)
    actual, lower, upper = (column.strip().casefold() for column in numeric_columns)
    feeder_name, model_name, time_name = (column.strip().casefold()
                                         for column in (feeder_column, model_column, time_column))
    if len({actual, lower, upper, feeder_name, model_name, time_name}) != 6:
        raise ValueError("select distinct columns for feeder, model version, target time, actual and both limits")
    id_name = id_column.strip().casefold() if id_column is not None else None
    if id_name == "":
        raise ValueError("--id-column needs a nonempty forecast key column from the CSV header")
    text_columns = (feeder_name, model_name, time_name)
    if id_name is not None:
        text_columns += (id_name,)
    records = _read_issued_records(batch, (actual, lower, upper), text_columns)
    labels = [field.strip() for field in records.header]
    indices = {label.casefold(): index for index, label in enumerate(labels)}
    feeder_index, model_index, time_index = (indices[name] for name in (feeder_name, model_name, time_name))

    versions: dict[str, None] = {}
    pairs: dict[tuple[str, datetime], dict[str, _BatchRecord]] = defaultdict(dict)
    uses_offsets = None
    for record in records.rows:
        feeder, version, raw_time = (record.fields[index] for index in (feeder_index, model_index, time_index))
        for name, key in ((feeder_name, feeder), (model_name, version)):
            if key != key.strip():
                raise ValueError(f"{record.location}, column {name!r}: remove leading and trailing whitespace "
                                 f"from {key!r} and rerun the comparison")
        time_location = f"{record.location}, column {time_name!r}"
        try:
            target = parse_target_time(raw_time)
        except ValueError as error:
            raise ValueError(f"{time_location}: {error}") from error
        aware = target.tzinfo is not None
        if uses_offsets is None:
            uses_offsets = aware
        if aware != uses_offsets:
            raise ValueError(f"{time_location}: mixed local and offset timestamps; use one convention for every row")
        if version not in versions and len(versions) == 2:
            raise ValueError(f"{record.location}, column {model_name!r}: found more than two model versions; "
                             "export only the two versions to compare")
        versions[version] = None
        _check_limits(record, upper)
        if peak_hours is not None:
            if aware and utc_offset is None:
                raise ValueError(f"{time_location}: target times have offsets; supply --utc-offset for the peak clock")
            if not aware and utc_offset is not None:
                raise ValueError(f"{time_location}: target times are local; drop --utc-offset or add offsets to the times")
            minute = (target.hour * 60 + target.minute + offset) % (24 * 60)
            in_peak = start <= minute < end if start < end else minute >= start or minute < end
            if not in_peak:
                continue
        pair = pairs[feeder, target]
        if version in pair:
            raise ValueError(f"{time_location}: duplicate target for feeder {feeder!r} and version {version!r} "
                             f"(first at {pair[version].location}); keep one issued interval per feeder, target and version")
        pair[version] = record

    if len(versions) != 2:
        raise ValueError(f"{records.rows[0].location}, column {model_name!r}: expected two model versions; "
                         "include both versions in the same CSV")
    grouped: dict[str, dict[str, _Totals]] = defaultdict(lambda: defaultdict(_Totals))
    overall = {version: _Totals() for version in versions}
    unpaired = 0
    context = _interval_context()
    for (feeder, _), pair in pairs.items():
        if len(pair) != 2:
            unpaired += 1
            continue
        first, second = pair.values()
        if first.values[0] != second.values[0]:
            raise ValueError(f"{second.location}, column {actual!r}: the actual value differs from the matching "
                             f"row at {first.location}; correct the actual value or target time")
        if id_name is not None:
            continue
        for version, record in pair.items():
            value, low, high = record.values
            try:
                width = context.subtract(high, low)
                covered = low <= value <= high
                grouped[feeder][version].add(covered, width, context)
                overall[version].add(covered, width, context)
            except DecimalException as error:
                raise ValueError(f"{record.location}, column {upper!r}: interval widths exceed the exact decimal range; "
                                 "rescale the actual and both limits to a shared unit") from error

    display = Context(prec=8, Emin=MIN_EMIN, Emax=MAX_EMAX)
    if id_name is None:
        if not grouped:
            raise ValueError(f"{records.rows[0].location}, column {time_name!r}: no matching feeder and target pairs; "
                             "check that both versions share target times and any selected peak hours")
        n = next(iter(overall.values())).count
        sample_label = "sample" if n == 1 else "samples"
        feeder_label = "feeder" if len(grouped) == 1 else "feeders"
        preamble = [
            f"Compared {n} paired {sample_label} across {len(grouped)} {feeder_label}.",
            " ".join(f"{_one_line(version)} covered {totals.covered / n:.2%} with mean width "
                     f"{totals.mean_width(display)} {unit}." for version, totals in overall.items()),
        ]
    else:
        if not pairs:
            raise ValueError(f"{records.rows[0].location}, column {time_name!r}: no targets in the selected peak hours; "
                             "check the peak range and clock offset or omit both peak options")
        target_label = "target" if len(pairs) == 1 else "targets"
        preamble = [f"Reviewed {len(pairs)} feeder {target_label}. "
                    f"{len(pairs) - unpaired} paired and {unpaired} missing a version."]
    preamble.append(f"Source file is {_one_line(batch.name)}. Nominal coverage is {nominal:.12g}%. "
                    "Endpoints count as covered.")
    sources = (_one_line(labels[indices[name]]) for name in (feeder_name, model_name, time_name, actual, lower, upper))
    preamble.append("Columns for feeder, model version, target time, actual, lower limit, and upper limit are "
                    + ", ".join(sources) + ".")
    if peak_hours is None:
        preamble.append("Included all target hours.")
    else:
        start_label, end_label = peak_hours.split("-")
        clock = f"UTC{utc_offset}" if utc_offset is not None else "the input clock"
        preamble.append(f"Included peak hours from {start_label} to {end_label} on {clock}. The end time is excluded.")
    if id_name is not None:
        id_index = indices[id_name]
        time_basis = "UTC" if uses_offsets else "the input clock"
        preamble.append(f"Forecast keys come from {_one_line(labels[id_index])}. Interval unit is {unit}. "
                        f"Target times use {time_basis}.")
        header, rows = _pair_details(pairs, sorted(versions), id_index, unpaired)
        write_report(output, header, rows, [batch], markdown=markdown, overwrite=overwrite, preamble=preamble)
        print(*preamble, f"Wrote {output}.", sep="\n")
        return
    if unpaired:
        forecast_label = "forecast" if unpaired == 1 else "forecasts"
        preamble.append(f"Excluded {unpaired} {forecast_label} with no matching version.")
    header = ["Feeder ID", "Model version", "Paired samples", "Coverage" if markdown else "Coverage (%)",
              f"Mean width ({unit})"]
    rows = []
    for feeder, model_totals in grouped.items():
        for version in versions:
            totals = model_totals[version]
            rate = f"{totals.covered / totals.count:.2%}"
            shown_coverage = f"{totals.covered}/{totals.count} ({rate})" if markdown else rate[:-1]
            rows.append([feeder, version, totals.count, shown_coverage, totals.mean_width(display)])

    write_report(output, header, rows, [batch], markdown=markdown, overwrite=overwrite, preamble=preamble)
    print(*preamble, f"Wrote {output}.", sep="\n")
