import zipfile

import pytest

from gtfs_validator.columncap import UNLIMITED, ColumnCapScanner, ColumnTooLong
from gtfs_validator.container import open_feed
from gtfs_validator.csvparse import parse_table
from gtfs_validator.notices import NoticeContainer
from gtfs_validator.parsefailure import (
    UNESCAPED_QUOTE_MESSAGE,
    UnescapedQuote,
    unexpected_character_message,
)
from gtfs_validator.table_status import TableLoad

HEADER = "stop_id,stop_name,stop_lat,stop_lon\n"


def scan(text: str, cap: int = 4096) -> list[str]:
    return list(ColumnCapScanner(cap).scan(text.splitlines(keepends=True)))


def failure_of(text: str, cap: int = 4096) -> UnescapedQuote:
    with pytest.raises(UnescapedQuote) as raised:
        scan(text, cap)
    return raised.value


def context_of(failure: UnescapedQuote) -> tuple[int, int, int, str]:
    return (failure.char_index, failure.column_index, failure.line_index, failure.content)


def test_a_quote_inside_a_quoted_field_fails_where_the_jar_stops():
    failure = failure_of(HEADER + 'S1,"Main "Street" Stop",40.7,-74.0\n')
    assert context_of(failure) == (47, 1, 1, "Main ")
    assert failure.message == UNESCAPED_QUOTE_MESSAGE


def test_content_after_whitespace_after_a_closing_quote_is_an_unexpected_character():
    failure = failure_of(HEADER + 'S1,"Main " Street",40.7,-74.0\n')
    assert context_of(failure) == (48, 1, 1, "Main ")
    assert failure.message == unexpected_character_message("S")


def test_the_offset_counts_utf16_units():
    failure = failure_of(HEADER + 'S1,"M\U0001f600\u00e9in "St",40.7,-74.0\n')
    assert context_of(failure) == (49, 1, 1, "M\U0001f600\u00e9in ")


def test_escape_pairs_before_the_stray_quote_collapse_in_the_parsed_content():
    assert failure_of(HEADER + 'S1,"ab""c"d",40.7,-74.0\n').content == 'ab"c'


def test_the_first_column_reports_column_zero():
    assert context_of(failure_of(HEADER + '"S"1,Main,40.7,-74.0\n')) == (40, 0, 1, "S")


def test_an_empty_quoted_prefix_fails_with_empty_content():
    assert context_of(failure_of(HEADER + 'S1,Main St,40.7,""x\n')) == (55, 3, 1, "")


def test_whitespace_before_the_opening_quote_still_opens_a_quoted_field_in_data_rows():
    assert context_of(failure_of(HEADER + 'S1, "Main "St"",40.7,-74.0\n')) == (48, 1, 1, "Main ")


def test_a_quoted_field_spanning_lines_reports_the_line_it_failed_on():
    failure = failure_of(HEADER + 'S1,"Main\nSt",40.7,-74.0\nS2,"Sec"ond",40.71,-74.01\n')
    assert context_of(failure) == (69, 1, 3, "Sec")


def test_a_header_cell_fails_at_line_zero():
    failure = failure_of('stop_id,"stop_na"me,stop_lat,stop_lon\nS1,Main,1,1\n')
    assert context_of(failure) == (18, 1, 0, "stop_na")


def test_the_header_reads_a_quote_after_whitespace_as_literal():
    text = 'stop_id, "stop_na"me,stop_lat,stop_lon\nS1,Main,1,1\n'
    assert scan(text) == text.splitlines(keepends=True)


def test_blank_lines_before_the_header_count_toward_the_offset_and_line():
    failure = failure_of('\n\nstop_id,stop_name,stop_lat,"stop"_lon\nS1,Main,1,1\n')
    assert context_of(failure) == (36, 3, 2, "stop")


def test_a_non_breaking_space_after_a_closing_quote_is_not_padding():
    assert failure_of(HEADER + 'S1,"Main St"\u00a0,40.7,-74.0\n').message == (
        UNESCAPED_QUOTE_MESSAGE
    )


@pytest.mark.parametrize(
    "row",
    [
        'S1,Main "St" Stop,40.7,-74.0\n',
        'S1,"Main ""St""",40.7,-74.0\n',
        'S1,"Main St"  ,40.7,-74.0\n',
        'S1,"Main St"\t,40.7,-74.0\n',
        'S1,"Main St" \x00 ,40.7,-74.0\n',
        'S1,"Main St",40.7,"-74.0" \n',
        'S1,"Main St"\r\n',
    ],
)
def test_shapes_the_jar_accepts_pass_through(row):
    assert scan(HEADER + row)[1] == row


def test_an_unlimited_cap_still_checks_quotes():
    with pytest.raises(UnescapedQuote):
        scan('area_id,area_name\nA1,"Are"a"\n', cap=UNLIMITED)


def test_the_cap_ignores_whitespace_skipped_before_a_data_field():
    assert len(scan("a,b,c,d\n" + "S1, " + "a" * 8 + ",1,1\n", cap=8)) == 2
    assert len(scan("a,b,c,d\n" + 'S1, "' + "a" * 8 + '",1,1\n', cap=8)) == 2


def test_a_stray_quote_is_measured_against_the_cap_where_it_sits():
    with pytest.raises(UnescapedQuote):
        scan("a,b,c,d\n" + 'S1,"' + "a" * 6 + '"xyz,1,1\n', cap=8)
    with pytest.raises(ColumnTooLong):
        scan("a,b,c,d\n" + 'S1,"' + "a" * 9 + '"xyz,1,1\n', cap=8)


def rows_and_notices(tmp_path, body):
    path = tmp_path / "feed.zip"
    with zipfile.ZipFile(path, "w") as zf:
        zf.writestr("stops.txt", body)
    notices = NoticeContainer()
    load = TableLoad()
    rows = list(parse_table(open_feed(path), "stops.txt", notices, load=load))
    found = [n for group in notices.grouped().values() for n in group]
    return rows, found, load


def test_the_row_before_a_failure_is_lost_as_the_jar_prefetches_it(tmp_path):
    rows, found, load = rows_and_notices(
        tmp_path, HEADER + "S1,Main St,40.7\n" + 'S2,"Sec"ond",40.71,-74.01\n'
    )
    assert rows == []
    assert [n.code for n in found] == ["csv_parsing_failed"]
    assert not load.is_indexable


def test_rows_two_before_a_failure_are_kept(tmp_path):
    rows, found, _ = rows_and_notices(
        tmp_path,
        HEADER
        + "S1,MAIN STREET,40.7,-74.0\nS3,Third,40.72,-74.02\n"
        + 'S2,"Sec"ond",40.71,-74.01\n',
    )
    assert [row["stop_id"] for row in rows] == ["S1"]
    context = dict(found[0].context)
    message = context.pop("message")
    assert context == {
        "filename": "stops.txt",
        "charIndex": 93,
        "columnIndex": 1,
        "lineIndex": 3,
        "parsedContent": "Sec",
    }
    state = (
        "Internal state when error was thrown: line=3, column=1, record=2, charIndex=93, "
        "headers=[stop_id, stop_name, stop_lat, stop_lon], content parsed=Sec"
    )
    assert message.startswith(
        UNESCAPED_QUOTE_MESSAGE + "\n" + state + "\nParser Configuration: CsvParserSettings:\n"
    )
    assert "\tMaximum number of characters per column=4096\n" in message
    assert message.endswith("Quote escape escape character=null\n" + state)
    assert len(message) == 1785


def test_a_header_failure_reads_no_rows(tmp_path):
    rows, found, load = rows_and_notices(tmp_path, 'stop_id,"stop_na"me\nS1,Main\n')
    assert rows == []
    assert [n.code for n in found] == ["csv_parsing_failed"]
    assert not load.is_indexable


def message_for(tmp_path, body):
    _, found, _ = rows_and_notices(tmp_path, body)
    return found[0].context["message"]


def test_the_column_cap_message_carries_the_parser_state_as_the_jar_does(tmp_path):
    message = message_for(tmp_path, HEADER + 'S1,"' + "a" * 4097 + '",40.7,-74.0\n')
    assert message.startswith(
        "Length of parsed input (4097) exceeds the maximum number of characters defined in "
        "your parser settings (4096). \nParser Configuration: CsvParserSettings:\n"
    )
    assert message.endswith(
        "Internal state when error was thrown: line=1, column=1, record=0, charIndex=4137, "
        "headers=[stop_id, stop_name, stop_lat, stop_lon], content parsed=" + "a" * 4096
    )
    assert len(message) == 5611


def test_an_empty_parsed_content_is_left_out_of_the_state(tmp_path):
    message = message_for(tmp_path, HEADER + 'S1,Main St,40.7,""x\n')
    assert message.endswith("headers=[stop_id, stop_name, stop_lat, stop_lon]")
    assert len(message) == 1745


def test_a_header_failure_has_no_headers_in_its_state(tmp_path):
    message = message_for(tmp_path, 'stop_id,"stop_na"me,stop_lat,stop_lon\nS1,Main,1,1\n')
    assert message.endswith("line=0, column=1, record=0, charIndex=18, content parsed=stop_na")
    assert len(message) == 1693


def test_blank_lines_are_not_records(tmp_path):
    message = message_for(tmp_path, HEADER + "S1,Main St,40.7,-74.0\n\n\n" + 'S2,"Sec"ond",1,1\n')
    assert "line=4, column=1, record=1, charIndex=69," in message


def test_parsed_content_holding_a_newline_keeps_only_the_headline(tmp_path):
    body = HEADER + 'S1,"Ma\n"in",40.7,-74.0\n'
    assert message_for(tmp_path, body) == UNESCAPED_QUOTE_MESSAGE
