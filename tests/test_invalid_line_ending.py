import zipfile

import pytest

from gtfs_validator.container import open_feed
from gtfs_validator.csvparse import parse_table
from gtfs_validator.lineendings import CR, CRCRLF, LineEndingInspector
from gtfs_validator.notices import NoticeContainer

HEADER = b"stop_id,stop_name,stop_lat,stop_lon\n"
ROW = b"S1,Main St,40.7,-74.0\n"
STRAY_QUOTE_ROW = b'S1,"Ma"in",40.7,-74.0\n'
HEADER_MISSING_STOP_ID = b"stop_name,stop_lat,stop_lon,stop_idx\n"


def finding_of(data: bytes, chunk: int = 7):
    inspector = LineEndingInspector()
    for start in range(0, len(data), chunk):
        inspector.feed(data[start : start + chunk])
    inspector.saw_eof = True
    found = inspector.at_end_of_input()
    return None if found is None else (found.row_number, found.line_ending)


@pytest.mark.parametrize("chunk", [1, 2, 3, 7, 4096])
@pytest.mark.parametrize(
    ("data", "expected"),
    [
        (b"a\nb\nc\n", None),
        (b"a\r\nb\r\nc\r\n", None),
        (b"a\rb\rc\r", (1, CR)),
        (b"a\nb\r\r\nc\n", (2, CRCRLF)),
        (b"a\nb\r\r\r\nc\n", (2, CRCRLF)),
        (b"a\nb\nc\rd\n", (3, CR)),
        (b"a\nb\r\n\r", (3, CR)),
        (b"a\nb\n\r", (3, CR)),
        (b"\r", (1, CR)),
        (b'a\n"b\rc"\n', (2, CR)),
        (b"a\r\nb\rc\r\r\n", (2, CR)),
    ],
)
def test_the_first_invalid_line_ending_is_found_whatever_the_chunking(data, expected, chunk):
    assert finding_of(data, chunk) == expected


def test_a_trailing_carriage_return_counts_only_once_the_end_was_read():
    inspector = LineEndingInspector()
    inspector.feed(b"a\nb\r")
    assert inspector.at_end_of_input() is None


def notices_for(tmp_path, body: bytes, compression: int = zipfile.ZIP_STORED):
    path = tmp_path / "feed.zip"
    with zipfile.ZipFile(path, "w", compression) as zf:
        zf.writestr("stops.txt", body)
    notices = NoticeContainer()
    list(parse_table(open_feed(path), "stops.txt", notices, required_columns=("stop_id",)))
    return [
        n.context for g in notices.grouped().values() for n in g if n.code == "invalid_line_ending"
    ]


def test_a_crcrlf_row_is_reported_on_its_line(tmp_path):
    assert notices_for(tmp_path, HEADER + ROW.replace(b"\n", b"\r\r\n") + ROW) == [
        {"filename": "stops.txt", "rowNumber": 2, "lineEnding": CRCRLF}
    ]


def test_crlf_throughout_is_valid(tmp_path):
    assert notices_for(tmp_path, (HEADER + ROW).replace(b"\n", b"\r\n")) == []


def test_a_byte_order_mark_does_not_shift_the_line(tmp_path):
    assert notices_for(tmp_path, b"\xef\xbb\xbf" + HEADER + ROW + ROW.replace(b"\n", b"\r")) == [
        {"filename": "stops.txt", "rowNumber": 3, "lineEnding": CR}
    ]


def test_a_failed_parse_drops_a_trailing_carriage_return_it_never_read_past(tmp_path):
    assert notices_for(tmp_path, HEADER + STRAY_QUOTE_ROW + ROW.replace(b"\n", b"\r")) == []


def test_a_failed_parse_still_reports_what_its_first_read_covered(tmp_path):
    body = HEADER + STRAY_QUOTE_ROW + ROW + b"S3,x,1,1\rS4,x,1,1\n"
    assert notices_for(tmp_path, body) == [
        {"filename": "stops.txt", "rowNumber": 4, "lineEnding": CR}
    ]


def padded_to(prefix: bytes, offset: int) -> bytes:
    filler = b"F,Filler,40.7,-74.0\n"
    body = prefix + filler * ((offset - len(prefix) - 16) // len(filler))
    return body + b"P," + b"a" * (offset - len(body) - 7) + b",1,1\n"


@pytest.mark.parametrize(("offset", "reported"), [(8190, True), (8191, False)])
def test_a_stored_entry_is_read_in_8192_byte_blocks(tmp_path, offset, reported):
    body = padded_to(HEADER + STRAY_QUOTE_ROW, offset)
    assert len(body) == offset
    found = notices_for(tmp_path, body + b"\rZ,1,1,1\n")
    assert bool(found) is reported


@pytest.mark.parametrize(("offset", "reported"), [(8190, True), (8191, False)])
def test_a_header_error_stops_after_the_first_block_too(tmp_path, offset, reported):
    body = padded_to(HEADER_MISSING_STOP_ID, offset)
    found = notices_for(tmp_path, body + b"\rZ,1,1,1\n")
    assert bool(found) is reported


def test_a_deflated_entry_is_read_a_whole_buffer_at_a_time(tmp_path):
    body = padded_to(HEADER + STRAY_QUOTE_ROW, 30000)
    assert notices_for(tmp_path, body + b"\rZ,1,1,1\n", zipfile.ZIP_DEFLATED) != []


def test_a_header_error_at_the_end_of_the_file_read_through_it(tmp_path):
    assert notices_for(tmp_path, HEADER_MISSING_STOP_ID.rstrip(b"\n") + b"\r") == [
        {"filename": "stops.txt", "rowNumber": 1, "lineEnding": CR}
    ]
