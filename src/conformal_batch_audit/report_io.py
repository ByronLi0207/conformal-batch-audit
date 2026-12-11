"""Date parsing and file output for handoff reports."""

import csv
from datetime import date, datetime, timezone
from html import escape
import os
from pathlib import Path
from stat import S_IMODE
from tempfile import NamedTemporaryFile
from typing import Iterable, Sequence
from urllib.parse import quote


_DATE_HELP = "use YYYY-MM-DD, YYYY/MM/DD, or month-first M/D/YYYY"
_DAY_FIRST_HELP = "convert day-first dates to YYYY-MM-DD"


def parse_date(value: str) -> date:
    for pattern in ("%Y-%m-%d", "%Y/%m/%d", "%m/%d/%Y"):
        try:
            return datetime.strptime(value.strip(), pattern).date()
        except ValueError:
            continue
    raise ValueError(f"invalid date {value!r}; {_DATE_HELP}; {_DAY_FIRST_HELP}")


def parse_timestamp(value: str) -> str:
    literal = value.strip()
    if "T" not in literal and not any(c.isspace() for c in literal):
        return parse_date(literal).isoformat()

    try:
        day, clock = literal.replace("T", " ", 1).split(maxsplit=1)
        day = parse_date(day).isoformat()
        iso = clock[:-1] + "+00:00" if clock.endswith("Z") else clock
        try:
            timestamp = datetime.fromisoformat(f"{day}T{iso}")
        except ValueError:
            time_format = "%H:%M:%S" if clock.count(":") == 2 else "%H:%M"
            if clock.upper().endswith(("AM", "PM")):
                time_format = time_format.replace("%H", "%I") + " %p"
            timestamp = datetime.strptime(f"{day} {clock}", f"%Y-%m-%d {time_format}")
        if timestamp.utcoffset() is not None:
            return timestamp.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")
        return timestamp.isoformat()
    except (ValueError, OverflowError) as error:
        raise ValueError(f"invalid timestamp {value!r}; use an ISO timestamp such as 2026-10-19T22:00Z "
                         f"or a date with an optional time ({_DATE_HELP}); {_DAY_FIRST_HELP}") from error


def parse_target_time(value: str) -> datetime:
    try:
        timestamp = parse_timestamp(value)
        if "T" in timestamp:
            return datetime.fromisoformat(timestamp.replace("Z", "+00:00"))
    except ValueError:
        pass
    raise ValueError(f"invalid target time {value.strip()!r}; include a clock time such as "
                     f"2026-10-19T22:00Z or 10/19/2026 3:00 PM; {_DAY_FIRST_HELP}")


def _markdown_text(value: object) -> str:
    text = escape(str(value), quote=False).replace("\r\n", "\n").replace("\r", "\n")
    for character in "\\`*_[]~|":
        text = text.replace(character, "\\" + character)
    return text.replace("\n", "<br>")


def write_report(
    path: Path, header: Sequence[str], rows: Iterable[Sequence[object]], inputs: Sequence[Path],
    *, markdown: bool, overwrite: bool, preamble: Sequence[str] = (), link_columns: Sequence[int] = (),
) -> None:
    destination = path.resolve()
    exists = destination.exists()
    if any(destination == source.resolve() or (exists and destination.samefile(source)) for source in inputs):
        raise ValueError(f"{path}: output matches an input file; choose a different output file")

    temporary = None
    try:
        if not overwrite and (exists or path.is_symlink()):
            raise FileExistsError
        encoding = "utf-8" if markdown else "utf-8-sig"
        with NamedTemporaryFile(mode="w", dir=path.parent, encoding=encoding, newline="", delete=False) as file:
            temporary = Path(file.name)
            if markdown:
                for line in preamble:
                    file.write(_markdown_text(line) + "\n\n")
                file.write("| " + " | ".join(map(_markdown_text, header)) + " |\n")
                file.write("| " + " | ".join("---" for _ in header) + " |\n")
                for row in rows:
                    cells = [_markdown_text(value) for value in row]
                    for index in link_columns:
                        if row[index]:
                            cells[index] = f"[{cells[index]}]({quote(str(row[index]))})"
                    file.write("| " + " | ".join(cells) + " |\n")
            else:
                writer = csv.writer(file)
                writer.writerow(header)
                writer.writerows(rows)
        if overwrite:
            if exists:
                temporary.chmod(S_IMODE(path.stat().st_mode))
            temporary.replace(path)
            temporary = None
        else:
            os.link(temporary, path)
    except FileExistsError as error:
        raise ValueError(f"{path}: output already exists; choose a new file or pass --overwrite-output") from error
    except OSError as error:
        raise ValueError(f"{path}: cannot write output ({error.strerror}); choose a writable file") from error
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)
