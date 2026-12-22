from __future__ import annotations

import csv
import io
from itertools import product

import pytest

from gtfs_validator.cleanlines import split_clean_lines
from gtfs_validator.csvquoting import is_cleanly_quoted

CAP = 4096
LONGEST_TEXT = 7


def _columns_by_the_reader(lines: list[str], width: int) -> list[list[str]] | None:
    if not all(is_cleanly_quoted(line) for line in lines):
        return None
    rows = list(csv.reader(lines))
    if any(len(row) != width for row in rows):
        return None
    return [list(column) for column in zip(*rows, strict=True)]


def _every_text(alphabet: str, longest: int):
    for length in range(longest + 1):
        for characters in product(alphabet, repeat=length):
            yield "".join(characters) + "\n"


@pytest.mark.parametrize("alphabet", ['a",\n', '",\r\n'])
@pytest.mark.parametrize("width", [2, 3])
def test_every_short_text_splits_as_the_reader_splits_it(alphabet, width):
    split = 0
    for text in _every_text(alphabet, LONGEST_TEXT):
        lines = io.StringIO(text, newline="\n").readlines()
        clean = split_clean_lines(lines, width, CAP)
        assert (None if clean is None else clean.columns) == _columns_by_the_reader(lines, width)
        split += clean is not None
    assert split > LONGEST_TEXT


def test_units_are_utf16_and_quotes_before_crlf_are_noticed():
    clean = split_clean_lines(['"a","😀"\r\n'], 2, CAP)
    assert clean == ([["a"], ["😀"]], 11 - 1, True)
    assert split_clean_lines(["a,b\r\n"], 2, CAP) == ([["a"], ["b"]], 5, False)


@pytest.mark.parametrize(("line", "units"), [("a,bcd\n", 6), ("a,😀\n", 8)])
def test_a_line_is_refused_once_it_could_hold_a_column_past_the_cap(line, units):
    assert split_clean_lines([line], 2, units) is not None
    assert split_clean_lines([line], 2, units - 1) is None
