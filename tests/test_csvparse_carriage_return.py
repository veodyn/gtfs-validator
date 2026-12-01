import zipfile

import pytest

from gtfs_validator.columncap import ColumnCapScanner, ColumnTooLong
from gtfs_validator.container import open_feed
from gtfs_validator.csvparse import parse_table
from gtfs_validator.notices import NoticeContainer
from gtfs_validator.parsefailure import UnescapedQuote, unexpected_character_message

HEADER = b"stop_id,stop_name,stop_lat\n"


def parsed(tmp_path, body: bytes):
    path = tmp_path / "feed.zip"
    with zipfile.ZipFile(path, "w") as zf:
        zf.writestr("stops.txt", body)
    notices = NoticeContainer()
    rows = list(
        parse_table(
            open_feed(path),
            "stops.txt",
            notices,
            known_columns=("stop_id", "stop_name", "stop_lat"),
        )
    )
    found = [(n.code, n.context) for g in notices.grouped().values() for n in g]
    return rows, found


def codes(found):
    return [code for code, _ in found if code != "invalid_line_ending"]


def test_a_file_with_only_carriage_returns_is_one_header_row(tmp_path):
    rows, found = parsed(tmp_path, b"stop_id,stop_name\rS1,Main\rS2,Second\r")
    assert rows == []
    assert [context["fieldName"] for code, context in found if code == "unknown_column"] == [
        "stop_name\rS1",
        "Main\rS2",
        "Second",
    ]


def test_a_carriage_return_inside_an_unquoted_value_is_content(tmp_path):
    rows, found = parsed(tmp_path, HEADER + b"S1,Main St,40.7\r\nS2,Second\r St,40.71\n")
    assert [row["stop_name"] for row in rows] == ["Main St", "Second\r St"]
    assert codes(found) == []


def test_a_carriage_return_inside_a_quoted_value_is_content(tmp_path):
    rows, _ = parsed(tmp_path, HEADER + b'S1,"Main\rSt",40.7\n')
    assert rows[0]["stop_name"] == "Main\rSt"


def test_padding_carriage_returns_are_trimmed_like_any_whitespace(tmp_path):
    rows, _ = parsed(tmp_path, HEADER + b'S1,\rMain\r,40.7\r\r\nS2,"Second"\r,40.71\r\n')
    assert [row["stop_name"] for row in rows] == ["Main", "Second"]
    assert [row["_row_number"] for row in rows] == [2, 3]


def test_a_lone_carriage_return_ending_the_file_is_an_empty_row(tmp_path):
    rows, found = parsed(tmp_path, HEADER + b"S1,Main,40.7\r\n\r")
    assert len(rows) == 1
    assert ("empty_row", {"filename": "stops.txt", "csvRowNumber": 3}) in found


def test_a_row_ending_in_a_bare_carriage_return_continues_on_the_next_line(tmp_path):
    rows, found = parsed(tmp_path, HEADER + b"S1,Main,40.7\rS2,Second,40.71\n")
    assert rows == []
    assert codes(found) == ["invalid_row_length"]


def test_a_crlf_terminator_counts_toward_the_column_cap():
    scanner = ColumnCapScanner(8)
    with pytest.raises(ColumnTooLong) as raised:
        list(scanner.scan(["a,b\r\n", "1,12345678\r\n"]))
    assert raised.value.char_index == 5 + 10 + 1


def test_trailing_spaces_count_toward_the_column_cap():
    with pytest.raises(ColumnTooLong) as raised:
        list(ColumnCapScanner(8).scan(["a,b\n", "1,12345678 ,\n"]))
    assert raised.value.content == "12345678"


def test_content_after_a_carriage_return_after_a_closing_quote_is_unexpected():
    with pytest.raises(UnescapedQuote) as raised:
        list(ColumnCapScanner().scan(["a,b\n", '1,"x"\ry\n']))
    assert raised.value.message == unexpected_character_message("y")
