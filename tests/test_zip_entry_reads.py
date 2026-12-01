from __future__ import annotations

import bz2
import json
import zlib

import pytest

from gtfs_validator.cli import main
from gtfs_validator.parsefailure import READ_FAILURE_PREFIX
from gtfs_validator.univocityappender import SEPARATOR_NOTE
from zipentry_feeds import (
    INVALID_BLOCK_TYPE,
    _members,
    deflate_failing_after,
    feed_with_methods,
    feed_with_payload,
    single_trip_stop_times,
)

HEADERS = "headers=[trip_id, arrival_time, departure_time, stop_id, stop_sequence]"


def _run(tmp_path, feed, threads: int = 1):
    out = tmp_path / "out"
    code = main(["-i", str(feed), "-o", str(out), "-d", "2026-06-01", "-t", str(threads)])
    return code, out


def _reports(out):
    report = json.loads((out / "report.json").read_text())
    errors = json.loads((out / "system_errors.json").read_text())
    return report["notices"], [notice["code"] for notice in errors["notices"]]


def _parsing_failure(out):
    notices, errors = _reports(out)
    assert errors == []
    (failure,) = [n for n in notices if n["code"] == "csv_parsing_failed"]
    assert failure["totalNotices"] == 1
    return failure["sampleNotices"][0]


def test_a_stream_that_fails_on_its_first_bytes_reports_the_raw_inflater_message(tmp_path):
    body = _members()["stop_times.txt"]
    feed = feed_with_payload(tmp_path / "feed.zip", "stop_times.txt", body, INVALID_BLOCK_TYPE)
    sample = _parsing_failure(_run(tmp_path, feed)[1])
    assert sample == {
        "filename": "stop_times.txt",
        "charIndex": 0,
        "columnIndex": -1,
        "lineIndex": -1,
        "message": "invalid block type",
        "parsedContent": "",
    }


def test_a_stream_that_fails_inside_the_first_buffer_reports_univocity_state_zero(tmp_path):
    body = _members()["stop_times.txt"]
    payload = deflate_failing_after(body, 10)
    feed = feed_with_payload(tmp_path / "feed.zip", "stop_times.txt", body, payload)
    sample = _parsing_failure(_run(tmp_path, feed)[1])
    assert (sample["charIndex"], sample["columnIndex"], sample["lineIndex"]) == (0, 0, 0)
    assert sample["message"].startswith(READ_FAILURE_PREFIX + "\nParser Configuration: ")
    assert sample["message"].endswith(
        "\nInternal state when error was thrown: line=0, column=0, record=0"
    )


def test_a_failure_after_the_first_buffer_keeps_the_rows_univocity_had_parsed(tmp_path):
    body = single_trip_stop_times(60000)
    payload = deflate_failing_after(body, 1300000)
    feed = feed_with_payload(tmp_path / "feed.zip", "stop_times.txt", body, payload)
    sample = _parsing_failure(_run(tmp_path, feed)[1])
    assert (sample["charIndex"], sample["columnIndex"], sample["lineIndex"]) == (1048576, 3, 35321)
    assert sample["parsedContent"] == ""
    assert sample["message"].endswith(
        "line=35321, column=3, record=35320, charIndex=1048576, " + HEADERS
    )


def test_a_carriage_return_in_the_field_appender_names_the_line_separators(tmp_path):
    body = single_trip_stop_times(60000, b"\r\n", 12)
    payload = deflate_failing_after(body, 1300000)
    feed = feed_with_payload(tmp_path / "feed.zip", "stop_times.txt", body, payload)
    sample = _parsing_failure(_run(tmp_path, feed)[1])
    assert (sample["columnIndex"], sample["lineIndex"], sample["parsedContent"]) == (
        4,
        34193,
        "34181\r",
    )
    note = SEPARATOR_NOTE + "34181[cr]\r" + "\0" * (4096 - 6)
    assert sample["message"].startswith(READ_FAILURE_PREFIX + note + "\nParser Configuration: ")


def test_a_bzip2_crc_error_is_found_while_reading_not_while_opening(tmp_path):
    body = _members()["stops.txt"]
    payload = bytearray(bz2.compress(body, 1))
    payload[10:14] = bytes(4)
    feed = feed_with_payload(tmp_path / "feed.zip", "stops.txt", body, bytes(payload), 12)
    code, out = _run(tmp_path, feed)
    assert code == 0
    assert _parsing_failure(out)["filename"] == "stops.txt"


@pytest.mark.parametrize("threads", [1, 2])
def test_data_that_is_not_bzip2_under_a_bzip2_label_stops_the_run(tmp_path, threads):
    body = _members()["stops.txt"]
    feed = feed_with_payload(tmp_path / "feed.zip", "stops.txt", body, body, 12)
    code, out = _run(tmp_path, feed, threads)
    assert code == 255
    assert not out.exists()


def test_a_crc_that_does_not_match_the_data_is_not_checked(tmp_path):
    body = _members()["stops.txt"]
    payload = body.replace(b"Main St", b"Main Sx")
    feed = feed_with_payload(tmp_path / "feed.zip", "stops.txt", body, payload, 0)
    assert _reports(_run(tmp_path, feed)[1])[1] == []


def test_a_declared_size_shorter_than_the_data_does_not_truncate_it(tmp_path):
    body = _members()["stops.txt"]
    deflated = zlib.compress(body, 6, -zlib.MAX_WBITS)
    feed = feed_with_payload(tmp_path / "feed.zip", "stops.txt", body[:-10], deflated)
    notices, errors = _reports(_run(tmp_path, feed)[1])
    assert errors == []
    assert "csv_parsing_failed" not in {n["code"] for n in notices}


@pytest.mark.parametrize("method", [1, 6, 9, 12])
def test_every_method_commons_compress_reads_validates_like_a_stored_entry(tmp_path, method):
    stored = feed_with_methods(tmp_path / "stored.zip", {"stops.txt": 0, "stop_times.txt": 0})
    other = feed_with_methods(
        tmp_path / "other.zip", {"stops.txt": method, "stop_times.txt": method}
    )
    expected = _reports(_run(tmp_path / "a", stored)[1])
    assert _reports(_run(tmp_path / "b", other)[1]) == expected


@pytest.mark.parametrize(
    ("offset_in_header", "replacement"),
    [pytest.param(0, b"PK\x07\x07", id="bad-magic"), pytest.param(30, b"stopz", id="bad-name")],
)
def test_the_local_header_supplies_only_its_lengths(tmp_path, offset_in_header, replacement):
    feed = feed_with_methods(tmp_path / "feed.zip", {})
    raw = bytearray(feed.read_bytes())
    start = raw.find(b"PK\x03\x04", raw.find(b"stops.txt") - 40) + offset_in_header
    raw[start : start + len(replacement)] = replacement
    feed.write_bytes(bytes(raw))
    assert _reports(_run(tmp_path, feed)[1])[1] == []


def _astral_stop_times(blank_lines: int) -> bytes:
    rows = [b"trip_id,arrival_time,departure_time,stop_id,stop_sequence\n" + b"\n" * blank_lines]
    for row in range(40000):
        stop = "Sé\U0001f600" if row % 3 else "Sé"
        rows.append(f"T1,08:00:00,08:00:00,{stop},{row + 1}\n".encode())
    return b"".join(rows)


@pytest.mark.parametrize(
    ("blank_lines", "line", "content"),
    [
        pytest.param(2, 33820, "Sé", id="buffer-ends-on-a-high-surrogate"),
        pytest.param(1, 33819, "Sé\ud83d", id="buffer-ends-on-a-low-surrogate"),
    ],
)
def test_a_buffer_boundary_counts_utf16_units(tmp_path, blank_lines, line, content):
    body = _astral_stop_times(blank_lines)
    payload = deflate_failing_after(body, 1300000)
    feed = feed_with_payload(tmp_path / "feed.zip", "stop_times.txt", body, payload)
    sample = _parsing_failure(_run(tmp_path, feed)[1])
    assert (sample["charIndex"], sample["columnIndex"], sample["lineIndex"]) == (1048576, 3, line)
    assert sample["parsedContent"] == content


def test_a_geojson_entry_that_cannot_be_inflated_is_malformed_json(tmp_path):
    geojson = b'{"type":"FeatureCollection","features":[]}'
    payload = deflate_failing_after(geojson, 20)
    feed = feed_with_payload(tmp_path / "feed.zip", "locations.geojson", geojson, payload)
    notices, errors = _reports(_run(tmp_path, feed)[1])
    assert errors == []
    (malformed,) = [n for n in notices if n["code"] == "malformed_json"]
    assert malformed["sampleNotices"] == [
        {
            "filename": "locations.geojson",
            "message": "java.util.zip.ZipException: invalid block type",
        }
    ]


@pytest.mark.parametrize(
    ("declared", "data", "method", "empty"),
    [
        pytest.param(b"", "stops", 8, False, id="declared-empty-deflated-rows"),
        pytest.param(b"", "stops", 0, False, id="declared-empty-stored-rows"),
        pytest.param("stops", b"", 8, True, id="declared-rows-deflated-nothing"),
    ],
)
def test_empty_file_follows_the_data_not_the_declared_size(tmp_path, declared, data, method, empty):
    stops = _members()["stops.txt"]
    declared = stops if declared == "stops" else declared
    data = stops if data == "stops" else data
    payload = zlib.compress(data, 6, -zlib.MAX_WBITS) if method == 8 else data
    feed = feed_with_payload(tmp_path / "feed.zip", "stops.txt", declared, payload, method)
    notices, _ = _reports(_run(tmp_path, feed)[1])
    assert ("empty_file" in {n["code"] for n in notices}) is empty


def test_a_buffer_ending_on_the_delimiter_after_a_quoted_field_has_moved_column(tmp_path):
    rows = [b"trip_id,arrival_time,departure_time,stop_id,stop_sequence\n" + b"\n" * 6]
    rows += [b'T1,"08:00:00",08:00:00,"S, 1",%d\n' % (n + 1) for n in range(40000)]
    body = b"".join(rows)
    payload = deflate_failing_after(body, 1300000)
    feed = feed_with_payload(tmp_path / "feed.zip", "stop_times.txt", body, payload)
    sample = _parsing_failure(_run(tmp_path, feed)[1])
    assert (sample["columnIndex"], sample["lineIndex"], sample["parsedContent"]) == (4, 29440, "")
