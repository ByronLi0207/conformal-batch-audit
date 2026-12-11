"""Compare issued intervals on matched targets from two model versions."""

from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime
from decimal import Context, Decimal, DecimalException, MAX_EMAX, MIN_EMIN
from pathlib import Path
import re
from typing import Optional
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from .cli import _BatchRecord, _interval_context, _one_line, parse_coverage
from .issued_intervals import _DAY_FIRST_SETTING, _check_limits, _outside_interval, _read_issued_records, _unit_label
from .report_io import parse_target_time, write_report


_CLOCK = r"([01][0-9]|2[0-3]):([0-5][0-9])"
_Target = tuple[str, datetime]
_Pairs = dict[_Target, dict[str, _BatchRecord]]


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


def _comparison_time(raw_time: str, location: str, uses_offsets: Optional[bool], *, day_first: bool) -> datetime:
    try:
        target = parse_target_time(raw_time, day_first=day_first)
    except ValueError as error:
        raise ValueError(f"{location}: {error}") from error
    if uses_offsets is not None and (target.tzinfo is not None) != uses_offsets:
        raise ValueError(f"{location}: mixed local and offset timestamps; use one convention for every row")
    return target


def _in_peak(target: datetime, location: str, peak: tuple[int, int, int],
             utc_offset: Optional[str], zone: Optional[ZoneInfo]) -> bool:
    start, end, offset = peak
    if start == end:
        return True
    if zone is not None:
        if target.tzinfo is None:
            raise ValueError(f"{location}: --time-zone needs target times with explicit offsets such as Z or -04:00")
        try:
            target = target.astimezone(zone)
        except OverflowError as error:
            raise ValueError(f"{location}: target is outside the supported local time range in {zone.key}") from error
    elif target.tzinfo is not None and utc_offset is None:
        raise ValueError(f"{location}: target times have offsets; supply --utc-offset or --time-zone for the peak clock")
    elif target.tzinfo is None and utc_offset is not None:
        raise ValueError(f"{location}: target times are local; drop --utc-offset or add offsets to the times")
    minute = (target.hour * 60 + target.minute + offset) % (24 * 60)
    return start <= minute < end if start < end else minute >= start or minute < end


def _peak_description(peak_hours: Optional[str], utc_offset: Optional[str], zone: Optional[ZoneInfo]) -> str:
    if peak_hours is None:
        return "Included all target hours."
    start_label, end_label = peak_hours.split("-")
    clock = f"UTC{utc_offset}" if utc_offset is not None else "the input clock"
    if zone is not None:
        clock = zone.key
    return f"Included peak hours from {start_label} to {end_label} on {clock}. The end time is excluded."


def _read_roster(
    roster: Path, feeder_name: str, time_name: str, uses_offsets: Optional[bool],
    peak: tuple[int, int, int], utc_offset: Optional[str], zone: Optional[ZoneInfo], *, day_first: bool,
) -> tuple[list[_Target], bool]:
    records = _read_issued_records(roster, (), (feeder_name, time_name))
    columns = [field.strip().casefold() for field in records.header]
    feeder_index, time_index = columns.index(feeder_name), columns.index(time_name)
    included = []
    seen = {}
    for record in records.rows:
        feeder, raw_time = record.fields[feeder_index], record.fields[time_index]
        if feeder != feeder.strip():
            raise ValueError(f"{record.location}, column {feeder_name!r}: remove leading and trailing whitespace "
                             f"from {feeder!r} to match the forecast file")
        location = f"{record.location}, column {time_name!r}"
        target = _comparison_time(raw_time, location, uses_offsets, day_first=day_first)
        uses_offsets = target.tzinfo is not None
        key = (feeder, target)
        if key in seen:
            raise ValueError(f"{location}: duplicate expected target for feeder {feeder!r} (first at {seen[key]}); "
                             "keep one roster row per feeder and target time")
        seen[key] = record.location
        if _in_peak(target, location, peak, utc_offset, zone):
            included.append(key)
    if not included:
        raise ValueError(f"{records.rows[0].location}, column {time_name!r}: no expected targets in the selected peak "
                         "hours; check the roster times, peak range and clock setting")
    return included, bool(uses_offsets)


def _pair_details(
    pairs: _Pairs, versions: list[str], id_index: int,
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


def _signoff_rows(
    pairs: _Pairs, old: str, new: str, id_index: int, actual: str, unit: str, context: Context,
) -> tuple[list[str], list[list[str]], int, int]:
    header = ["Feeder ID", "Target time", "Result", "Old forecast key", "New forecast key",
              f"Actual ({unit})", f"Breached limit ({unit})", f"Amount outside ({unit})"]
    missing_both = missing_one = 0
    dispatch = []
    for (feeder, target), pair in pairs.items():
        old_record, new_record = pair.get(old), pair.get(new)
        actual_value = limit = amount = ""
        severity = Decimal(0)
        if old_record is None and new_record is None:
            missing_both += 1
            priority, result = 0, "Missing both forecasts"
        elif old_record is None or new_record is None:
            missing_one += 1
            priority, result = 1, "Missing new forecast" if old_record else "Missing old forecast"
            actual_value = str(next(iter(pair.values())).values[0])
        else:
            old_value, old_low, old_high = old_record.values
            if not old_low <= old_value <= old_high:
                continue
            direction, severity = _outside_interval(new_record, actual, context)
            if not severity:
                continue
            priority, result = 2, f"New miss {direction.lower()}"
            value, low, high = new_record.values
            actual_value, limit, amount = str(value), str(low if value < low else high), str(severity)
        row = [feeder, target.isoformat().replace("+00:00", "Z"), result,
               old_record.fields[id_index] if old_record else "", new_record.fields[id_index] if new_record else "",
               actual_value, limit, amount]
        dispatch.append((priority, severity.copy_negate(), target, feeder, row))
    rows = [row for _, _, _, _, row in sorted(dispatch)]
    included = [index for index in range(len(header)) if index < 3 or any(row[index] for row in rows)]
    return ([header[index] for index in included], [[row[index] for index in included] for row in rows],
            missing_one, missing_both)


def _signoff_coverage(
    scope: str, totals: dict[str, _Totals], versions: tuple[str, str], unit: str, display: Context,
) -> str:
    if not totals or not totals[versions[0]].count:
        return f"{scope} has no pairs for coverage or mean width."
    shown = []
    for version in versions:
        values = totals[version]
        shown.append(f"{_one_line(version)} {values.covered}/{values.count} covered "
                     f"({values.covered / values.count:.2%}), mean width {values.mean_width(display)} {unit}")
    return f"{scope} paired forecasts show " + " and ".join(shown) + "."


def compare_intervals(
    batch: Path, numeric_columns: tuple[str, str, str], feeder_column: str, model_column: str,
    time_column: str, unit: str, *, coverage: str, peak_hours: Optional[str], utc_offset: Optional[str],
    output: Path, markdown: bool, overwrite: bool, id_column: Optional[str] = None,
    old_version: Optional[str] = None, new_version: Optional[str] = None, roster: Optional[Path] = None,
    roster_feeder_column: Optional[str] = None, roster_time_column: Optional[str] = None,
    time_zone: Optional[str] = None, day_first: bool = False,
) -> None:
    unit = _unit_label(unit)
    nominal = float(parse_coverage(coverage)) * 100
    zone = None
    if time_zone is not None:
        if utc_offset is not None:
            raise ValueError("choose either --time-zone or --utc-offset")
        if peak_hours is None:
            raise ValueError("--time-zone needs --peak-hours; supply both options or drop the time zone")
        try:
            zone = ZoneInfo(time_zone)
        except (ValueError, ZoneInfoNotFoundError) as error:
            raise ValueError(f"--time-zone {time_zone!r}: unknown or unavailable IANA time zone; "
                             "use a name such as America/Toronto and ensure time zone data are installed") from error
    peak = _peak_settings(peak_hours, utc_offset)
    actual, lower, upper = (column.strip().casefold() for column in numeric_columns)
    feeder_name, model_name, time_name = (column.strip().casefold()
                                         for column in (feeder_column, model_column, time_column))
    if len({actual, lower, upper, feeder_name, model_name, time_name}) != 6:
        raise ValueError("select distinct columns for feeder, model version, target time, actual and both limits")
    id_name = id_column.strip().casefold() if id_column is not None else None
    if id_name == "":
        raise ValueError("--id-column needs a nonempty forecast key column from the CSV header")
    if roster is None and (roster_feeder_column is not None or roster_time_column is not None):
        raise ValueError("--roster-feeder-column and --roster-time-column need --roster; supply it or drop the options")
    signoff_versions = None
    if roster is not None or old_version is not None or new_version is not None:
        if not old_version or not new_version or id_name is None:
            raise ValueError("sign-off needs --old-version, --new-version and --id-column; supply both version names "
                             "and the original forecast key column")
        if (old_version != old_version.strip() or new_version != new_version.strip()
                or not old_version.isprintable() or not new_version.isprintable() or old_version == new_version):
            raise ValueError("--old-version and --new-version need distinct version names without surrounding "
                             "whitespace; copy the names from the forecast CSV")
        signoff_versions = (old_version, new_version)
    text_columns = (feeder_name, model_name, time_name)
    if id_name is not None:
        text_columns += (id_name,)
    records = _read_issued_records(batch, (actual, lower, upper), text_columns, allow_empty=roster is not None)
    labels = [field.strip() for field in records.header]
    indices = {label.casefold(): index for index, label in enumerate(labels)}
    feeder_index, model_index, time_index = (indices[name] for name in (feeder_name, model_name, time_name))

    versions: dict[str, None] = dict.fromkeys(signoff_versions or ())
    available_versions: set[str] = set()
    pairs: _Pairs = defaultdict(dict)
    uses_offsets = None
    ignored_rows = 0
    for record in records.rows:
        feeder, version, raw_time = (record.fields[index] for index in (feeder_index, model_index, time_index))
        for name, key in ((feeder_name, feeder), (model_name, version)):
            if key != key.strip():
                raise ValueError(f"{record.location}, column {name!r}: remove leading and trailing whitespace "
                                 f"from {key!r} and rerun the comparison")
        if signoff_versions is not None:
            available_versions.add(version)
            if version not in versions:
                ignored_rows += 1
                continue
        time_location = f"{record.location}, column {time_name!r}"
        target = _comparison_time(raw_time, time_location, uses_offsets, day_first=day_first)
        uses_offsets = target.tzinfo is not None
        if version not in versions and len(versions) == 2:
            raise ValueError(f"{record.location}, column {model_name!r}: found more than two model versions; "
                             "export only the two versions to compare")
        versions[version] = None
        _check_limits(record, upper)
        if not _in_peak(target, time_location, peak, utc_offset, zone):
            continue
        pair = pairs[feeder, target]
        if version in pair:
            raise ValueError(f"{time_location}: duplicate target for feeder {feeder!r} and version {version!r} "
                             f"(first at {pair[version].location}); keep one issued interval per feeder, target and version")
        pair[version] = record

    if signoff_versions is not None and available_versions:
        available = sorted(available_versions)
        messages = []
        for option, name in zip(("--old-version", "--new-version"), signoff_versions):
            if name in available_versions:
                continue
            matches = [repr(version) for version in available if version.casefold() == name.casefold()]
            if roster is not None and not matches:
                continue
            message = f"{option} {name!r} matches no rows."
            if matches:
                message += f" Did you mean {' or '.join(matches)}?"
            messages.append(message)
        if messages:
            raise ValueError(f"{batch}, column {labels[model_index]!r}: {' '.join(messages)} "
                             f"Available versions are {', '.join(map(repr, available))}. "
                             "Use the exact version names from the CSV.")
    if len(versions) != 2:
        raise ValueError(f"{records.rows[0].location}, column {model_name!r}: expected two model versions; "
                         "include both versions in the same CSV")
    ignored_targets = 0
    if roster is not None:
        roster_feeder = feeder_name if roster_feeder_column is None else roster_feeder_column.strip().casefold()
        roster_time = time_name if roster_time_column is None else roster_time_column.strip().casefold()
        if not roster_feeder or not roster_time or roster_feeder == roster_time:
            raise ValueError("select two distinct nonempty roster column names for feeder and target time")
        expected, uses_offsets = _read_roster(
            roster, roster_feeder, roster_time, uses_offsets, peak, utc_offset, zone, day_first=day_first,
        )
        ignored_targets = len(pairs.keys() - expected)
        pairs = {key: pairs.get(key, {}) for key in expected}
    if signoff_versions is not None and not pairs:
        raise ValueError(f"{records.rows[0].location}, column {time_name!r}: no targets for the selected versions "
                         "and hours; check the version names and peak settings or supply --roster")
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
        if id_name is not None and signoff_versions is None:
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
    if signoff_versions is not None:
        assert id_name is not None
        old, new = signoff_versions
        header, rows, missing_one, missing_both = _signoff_rows(pairs, old, new, indices[id_name], actual, unit, context)
        count = len(pairs)
        paired = count - missing_one - missing_both
        missing = missing_one + missing_both
        target_label = "target" if count == 1 else "targets"
        if roster is not None:
            conclusion = (f"Expected {count} feeder {target_label}. {paired} paired, {missing_one} missing one version, "
                          f"{missing_both} missing both versions.")
        else:
            conclusion = (f"Observed {count} feeder {target_label}. {paired} paired, {missing_one} missing one "
                          "version. Targets missing both versions require a roster.")
        dispatch_label = "target" if len(rows) == 1 else "targets"
        summary = [conclusion, f"Follow up on {len(rows)} {dispatch_label} ({missing} with missing forecasts, "
                               f"{len(rows) - missing} with new misses)."]
        summary.append(_signoff_coverage("Overall", overall, signoff_versions, unit, display))
        for feeder in sorted({feeder for feeder, _ in pairs}):
            totals = grouped.get(feeder, {})
            summary.append(_signoff_coverage(f"Feeder {_one_line(feeder)}", totals, signoff_versions, unit, display))
        sources = [batch]
        settings = [f"Forecast file is {_one_line(batch.name)}."]
        if roster is not None:
            sources.append(roster)
            settings.append(f"Roster file is {_one_line(roster.name)}.")
        time_basis = "UTC" if uses_offsets else "the input clock"
        settings.extend([f"Old version is {_one_line(old)}. New version is {_one_line(new)}. Interval unit is {unit}. "
                         f"Nominal coverage is {nominal:.12g}%. Endpoints count as covered.",
                         _peak_description(peak_hours, utc_offset, zone),
                         f"Forecast keys come from {_one_line(labels[indices[id_name]])}. Target times use {time_basis}."])
        if day_first:
            settings.append(_DAY_FIRST_SETTING)
        if ignored_rows:
            row_label = "row" if ignored_rows == 1 else "rows"
            settings.append(f"Skipped {ignored_rows} forecast {row_label} for other versions.")
        if ignored_targets:
            target_label = "target" if ignored_targets == 1 else "targets"
            settings.append(f"Skipped {ignored_targets} forecast {target_label} outside the selected roster.")
        preamble = summary + settings
        write_report(output, header, rows, sources, markdown=markdown, overwrite=overwrite, preamble=preamble)
        print(*preamble, f"Wrote {output}.", sep="\n")
        return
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
    preamble.append(_peak_description(peak_hours, utc_offset, zone))
    if day_first:
        preamble.append(_DAY_FIRST_SETTING)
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
