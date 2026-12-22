"""Stage 2: stream a table's rows and report header and row-shape problems.

Row-drop semantics mirror upstream RowParser.checkRowLength: only an empty row
or a header/row length mismatch drops a row. Nothing else does.
"""

from __future__ import annotations

import csv
import re
from collections.abc import Iterable, Iterator

from gtfs_validator.cleanbatches import (
    MAX_ROW_NUMBER,
    CleanBatch,
    HeaderTyper,
    clean_batches,
)
from gtfs_validator.columncap import DEFAULT_MAX_CHARS_PER_COLUMN, truncate_header
from gtfs_validator.csvheader import check_header
from gtfs_validator.csvquoting import (
    RowText,
    univocity_header,
    univocity_header_reverts,
    univocity_values,
)
from gtfs_validator.javaio import JavaStreamError
from gtfs_validator.javareader import FillLines, UnivocityInput
from gtfs_validator.javatext import utf16_length
from gtfs_validator.lineendings import LineEndingInspector
from gtfs_validator.notices import Notice, NoticeContainer, Severity
from gtfs_validator.parsefailure import (
    ParseFailure,
    ParserState,
    ReadFailure,
    unreadable_head_notice,
)
from gtfs_validator.rowlookahead import ParseStop, Record, fetched_one_ahead, is_skipped_line
from gtfs_validator.skippingscanner import SkippingScanner
from gtfs_validator.table_status import TableLoad, TableStatus

BARE_CARRIAGE_RETURNS = re.compile(r"(?<!\r)\r+(?![\r\n])")
CARRIAGE_RETURN_STANDIN = "\ud800"

Row = dict[str, object]


def _lines_in(text: str) -> int:
    """How many physical lines a row's source occupies.

    A row holding a quoted newline spans more than one, and the last line of a file need not be
    terminated, so the terminator count alone is short by one there.
    """
    return text.count("\n") + (0 if text.endswith("\n") else 1)


def _with_bare_carriage_returns_shielded(lines: Iterable[str]) -> Iterator[str]:
    for line in lines:
        if _has_bare_carriage_return(line):
            line = BARE_CARRIAGE_RETURNS.sub(_standins_for, line)
        yield line


def _has_bare_carriage_return(text: str) -> bool:
    return "\r" in text and text.count("\r") != text.count("\r\n")


def _standins_for(match: re.Match[str]) -> str:
    return CARRIAGE_RETURN_STANDIN * len(match.group())


def _records(reader: Iterator[list[str]], source: RowText) -> Iterator[Record]:
    for values in reader:
        text = source.take()
        if _has_bare_carriage_return(text):
            values = [value.replace(CARRIAGE_RETURN_STANDIN, "\r") for value in values]
        yield values, text


def parse_table(
    feed,
    filename: str,
    notices: NoticeContainer,
    required_columns: Iterable[str] = (),
    recommended_columns: Iterable[str] = (),
    known_columns: Iterable[str] = (),
    load: TableLoad | None = None,
    max_chars_per_column: int = DEFAULT_MAX_CHARS_PER_COLUMN,
    stop_on_header_errors: bool = True,
    lenient_quotes: bool = False,
    header_typer: HeaderTyper | None = None,
) -> Iterator[Row | CleanBatch]:
    """Stream one table's rows as text, reporting header and row-shape problems.

    `stop_on_header_errors` is what `CsvFileLoader` does and what every caller in
    the validating path wants: an ERROR in the header returns a container marked
    INVALID_HEADERS and the rows are never scanned. `reading.open_raw_view`
    passes False, because a reader with no schema has no header it can refuse
    and withholding the rows is the one thing it must never do.
    """
    load = load if load is not None else TableLoad()
    stop = ParseStop()
    with feed.open_table(filename) as raw:
        source = UnivocityInput(raw, LineEndingInspector())
        try:
            if _head_is_unreadable(source, filename, notices, load):
                return
            yield from _parsed_rows(
                source,
                filename,
                notices,
                load,
                stop,
                required_columns,
                recommended_columns,
                known_columns,
                max_chars_per_column,
                stop_on_header_errors,
                lenient_quotes,
                header_typer,
            )
        finally:
            finding = source.line_ending_finding(stop.units)
            if finding is not None:
                notices.add(finding.notice(filename))


def _head_is_unreadable(
    source: UnivocityInput, filename: str, notices: NoticeContainer, load: TableLoad
) -> bool:
    try:
        source.open()
    except JavaStreamError as failure:
        notices.add(unreadable_head_notice(filename, failure.java_message))
        load.fail(TableStatus.INVALID_HEADERS)
        return True
    return False


def _parsed_rows(
    stream: UnivocityInput,
    filename: str,
    notices: NoticeContainer,
    load: TableLoad,
    stop: ParseStop,
    required_columns: Iterable[str],
    recommended_columns: Iterable[str],
    known_columns: Iterable[str],
    max_chars_per_column: int,
    stop_on_header_errors: bool,
    lenient_quotes: bool,
    header_typer: HeaderTyper | None,
) -> Iterator[Row | CleanBatch]:
    scanner = SkippingScanner(max_chars_per_column, lenient_quotes, stream.fill_starts)
    lines = FillLines(stream)
    source = RowText(scanner.scan(lines))
    records = _records(csv.reader(_with_bare_carriage_returns_shielded(source)), source)
    line_number = 0
    header_units = 0
    try:
        while True:
            raw_header, header_text = next(records)
            line_number += _lines_in(header_text)
            header_units += utf16_length(header_text)
            if not is_skipped_line(header_text):
                break
    except StopIteration:
        load.fail(TableStatus.EMPTY_FILE)
        return
    except ParseFailure as failure:
        notices.add(failure.notice(filename, ParserState(0, None, max_chars_per_column)))
        unreadable = isinstance(failure, ReadFailure)
        load.fail(TableStatus.INVALID_HEADERS if unreadable else TableStatus.UNPARSABLE_ROWS)
        stop.units = failure.stop_units
        return
    header = univocity_header(truncate_header(univocity_header_reverts(raw_header, header_text)))

    load.columns = frozenset(header)
    header_notices = NoticeContainer()
    check_header(
        filename,
        header,
        header_notices,
        required_columns,
        recommended_columns,
        known_columns,
    )
    notices.merge(header_notices)
    if stop_on_header_errors and header_notices.has_errors():
        load.fail(TableStatus.INVALID_HEADERS)
        if header_text.endswith("\n"):
            stop.units = header_units
        return

    for record in fetched_one_ahead(
        records,
        filename,
        notices,
        load,
        stop,
        header,
        max_chars_per_column,
        one_ahead=not lenient_quotes,
        batches=clean_batches(lines, scanner, header, header_typer),
    ):
        if isinstance(record, CleanBatch):
            line_number += record.row_count
            yield record
            continue
        raw_values, row_text = record
        line_number += _lines_in(row_text)
        row_number = line_number
        values = univocity_values(raw_values, row_text)
        if row_number > MAX_ROW_NUMBER:
            notices.add(
                Notice(
                    "too_many_rows",
                    Severity.ERROR,
                    {"filename": filename, "rowNumber": row_number},
                )
            )
            load.fail(TableStatus.UNPARSABLE_ROWS)
            return
        if len(values) == 0:
            continue
        if len(values) == 1 and values[0] == "":
            if is_skipped_line(row_text):
                continue
            notices.add(
                Notice(
                    "empty_row",
                    Severity.WARNING,
                    {"filename": filename, "csvRowNumber": row_number},
                )
            )
            continue
        if len(values) != len(header):
            notices.add(
                Notice(
                    "invalid_row_length",
                    Severity.ERROR,
                    {
                        "filename": filename,
                        "csvRowNumber": row_number,
                        "rowLength": len(values),
                        "headerCount": len(header),
                    },
                )
            )
            load.fail(TableStatus.UNPARSABLE_ROWS)
            continue

        yield _named_row(header, values, row_number)


def _named_row(header: list[str], values: list[str], row_number: int) -> Row:
    row: Row = {"_row_number": row_number}
    for field, value in zip(header, values, strict=False):
        if field == "":
            continue
        row[field] = value
    return row
