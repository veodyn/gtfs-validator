from __future__ import annotations

import csv
from collections.abc import Sequence
from itertools import repeat
from typing import NamedTuple

from gtfs_validator.csvquoting import DELIMITER, QUOTE, every_line_is_cleanly_quoted
from gtfs_validator.javatext import utf16_length

LINE_FEED = "\n"
CARRIAGE_RETURN = "\r"
CRLF = "\r\n"
MAX_UTF16_UNITS_PER_CHARACTER = 2

Columns = list[list[str]]


class CleanLines(NamedTuple):
    columns: Columns
    units: int
    has_quoted_field_before_crlf: bool


def split_clean_lines(lines: Sequence[str], width: int, cap: int) -> CleanLines | None:
    text = "".join(lines)
    if _may_exceed(cap, lines, text) or _has_bare_carriage_return(text):
        return None
    if QUOTE not in text:
        columns = _split_unquoted(lines, text, width)
    else:
        columns = _split_fully_quoted(len(lines), text, width)
        if columns is None:
            columns = _split_partly_quoted(lines, width)
    if columns is None:
        return None
    return CleanLines(columns, utf16_length(text), QUOTE + CRLF in text)


def _may_exceed(cap: int, lines: Sequence[str], text: str) -> bool:
    longest = max(map(len, lines))
    return longest * (1 if text.isascii() else MAX_UTF16_UNITS_PER_CHARACTER) > cap


def _has_bare_carriage_return(text: str) -> bool:
    return CARRIAGE_RETURN in text and text.count(CARRIAGE_RETURN) != text.count(CRLF)


def _every_nth(cells: list[str], width: int) -> Columns:
    return [cells[position::width] for position in range(width)]


def _split_unquoted(lines: Sequence[str], text: str, width: int) -> Columns | None:
    if set(map(str.count, lines, repeat(DELIMITER))) != {width - 1}:
        return None
    if CARRIAGE_RETURN in text:
        text = text.replace(CRLF, LINE_FEED)
    cells = text.replace(LINE_FEED, DELIMITER).split(DELIMITER)
    cells.pop()
    return _every_nth(cells, width)


def _split_fully_quoted(line_count: int, text: str, width: int) -> Columns | None:
    pieces = text.split(QUOTE)
    after_each_field = pieces[2::2]
    if pieces[0] or len(after_each_field) != line_count * width:
        return None
    if after_each_field.count(DELIMITER) != line_count * (width - 1):
        return None
    if not {LINE_FEED, CRLF}.issuperset(after_each_field[width - 1 :: width]):
        return None
    return _every_nth(pieces[1::2], width)


def _split_partly_quoted(lines: Sequence[str], width: int) -> Columns | None:
    if not every_line_is_cleanly_quoted(lines):
        return None
    rows = list(csv.reader(lines))
    if set(map(len, rows)) != {width}:
        return None
    return list(map(list, zip(*rows, strict=True)))
