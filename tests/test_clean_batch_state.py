from __future__ import annotations

import pytest

from batchedload import TextFeed, load_both_ways, quoted, stop_time, table_text
from gtfs_validator import cleanbatches, javareader, parallel_load, reading
from gtfs_validator.notices import NoticeContainer
from gtfs_validator.schema import load_schemas
from gtfs_validator.skippingscanner import writes_still_visible
from gtfs_validator.store import FeedStore

CLEAN_ROWS = 9
OPENS_A_QUOTE = '"T1","08:00:00","08:00:00","S1","1'
STRAY_QUOTE = '"T1"x,08:00:00,08:00:00,S1,1'
TOO_WIDE = "T1,08:00:00,08:00:00," + "S" * 81 + ",1"
WORKERS = 3


def _clean(count: int = CLEAN_ROWS) -> list[str]:
    return [stop_time(n) for n in range(count)]


def _failure(outcome) -> dict:
    return next(context for code, context in outcome.notices if code == "csv_parsing_failed")


@pytest.mark.parametrize("clean_rows", range(1, 10))
@pytest.mark.parametrize("failing_line", [STRAY_QUOTE, TOO_WIDE])
@pytest.mark.parametrize("end", ["\n", "\r\n"])
def test_a_failure_after_a_batch_reports_where_it_happened(
    monkeypatch, clean_rows, failing_line, end
):
    text = table_text([*_clean(clean_rows), failing_line, *_clean()], end=end)
    outcome = load_both_ways(monkeypatch, text, cap=80)
    failure = _failure(outcome)
    assert failure["lineIndex"] == clean_rows + 1
    assert f"record={clean_rows}" in failure["message"]
    assert [row[0] for row in outcome.rows] == list(range(2, clean_rows + 1))
    assert outcome.status == "UNPARSABLE_ROWS"


def test_character_offsets_after_a_batch_count_utf16_units(monkeypatch):
    lines = [stop_time(n, stop_id="S") + ",😀" for n in range(CLEAN_ROWS)]
    header = "trip_id,arrival_time,departure_time,stop_id,stop_sequence,stop_headsign"
    text = table_text([*lines, STRAY_QUOTE], header)
    outcome = load_both_ways(monkeypatch, text)
    units_before_stray = len(text[: text.index("x,")].encode("utf-16-le")) // 2
    assert outcome.rows_in_batches
    assert _failure(outcome)["charIndex"] == units_before_stray + 1


@pytest.mark.parametrize("clean_rows", range(1, 10))
def test_the_row_before_a_read_failure_is_dropped_after_a_batch(monkeypatch, clean_rows):
    text = table_text([*_clean(clean_rows), OPENS_A_QUOTE, *_clean()])
    outcome = load_both_ways(monkeypatch, text, fails_at_end=True)
    assert [row[0] for row in outcome.rows] == list(range(2, clean_rows + 1))
    assert f"record={clean_rows}" in _failure(outcome)["message"]


@pytest.mark.parametrize("last_cells", [["1111", "22", "3"], ["3", "22", "1111"], ["22", "1111"]])
@pytest.mark.parametrize("clean_rows", [5, 6, 7])
def test_text_left_behind_by_skipped_quoted_rows_reaches_a_read_failure(
    monkeypatch, last_cells, clean_rows
):
    header = "stop_id,area_id"
    leaves_line_feeds = '"S","a\nb\nc\nd\ne\nf\ng"'
    skipped = [quoted(f"S,{last_cells[n % len(last_cells)]}") for n in range(clean_rows)]
    text = table_text([leaves_line_feeds, *skipped, '"S","'], header, end="\r\n")
    outcome = load_both_ways(monkeypatch, text, "stop_areas.txt", fails_at_end=True)
    assert outcome.rows_in_batches
    assert "Identified line separator characters" in _failure(outcome)["message"]


def test_only_writes_that_later_ones_leave_visible_are_replayed():
    assert writes_still_visible(["abcd", "xyz", "12", "34"]) == ["abcd", "xyz", "34"]
    assert writes_still_visible(["a", "bcd"]) == ["bcd"]
    assert writes_still_visible([""]) == [""]
    assert writes_still_visible([]) == []


@pytest.mark.parametrize("buffer_units", [40, 64, 150, 151, 152, 300])
@pytest.mark.parametrize("fails_at_end", [False, True])
@pytest.mark.parametrize("quoting", [str, quoted])
@pytest.mark.parametrize("last_line", [None, "T1", OPENS_A_QUOTE])
def test_batches_stop_at_the_edges_of_the_read_buffer(
    monkeypatch, buffer_units, fails_at_end, quoting, last_line
):
    monkeypatch.setattr(javareader, "UNIVOCITY_BUFFER_UNITS", buffer_units)
    lines = [quoting(line) for line in _clean(20)] + ([last_line] if last_line else [])
    text = table_text(lines, end="\r\n")
    load_both_ways(monkeypatch, text, fails_at_end=fails_at_end)
    load_both_ways(monkeypatch, text.rstrip(), fails_at_end=fails_at_end)


def test_no_batch_starts_while_the_scanner_is_inside_a_quoted_field(monkeypatch):
    scanner_sees_an_open_quote = 'T1,08:00:00,08:00:00, "S1'
    lines = [*_clean(3), scanner_sees_an_open_quote, *_clean(9), 'x"', *_clean(3)]
    outcome = load_both_ways(monkeypatch, table_text(lines), batch_lines=2)
    row_with_open_quote = 5
    assert not outcome.rows_in_batches & set(range(row_with_open_quote, row_with_open_quote + 10))


def test_the_first_bad_line_ending_is_reported_behind_batches(monkeypatch):
    text = table_text([*_clean(), stop_time(1) + "\r", *_clean()])
    text = text.replace(stop_time(1) + "\r\n", stop_time(1) + "\r\r\n")
    outcome = load_both_ways(monkeypatch, text)
    assert "invalid_line_ending" in outcome.codes()
    assert outcome.rows_in_batches


class _InProcessPool:
    def __init__(self, processes: int) -> None:
        self.processes = processes

    def __enter__(self):
        return self

    def __exit__(self, *_: object) -> None:
        pass

    def starmap(self, function, jobs):
        return [function(*job) for job in jobs]


class _InProcessContext:
    Pool = _InProcessPool


class _OneTableFeed(TextFeed):
    filenames = ("stop_times.txt",)
    entry_of = frozenset(filenames)

    def entry_name(self, name: str) -> str:
        return name


def _loaded(text: str, threads: int):
    notices, errors = NoticeContainer(), NoticeContainer()
    with FeedStore.open() as store:
        loads = reading.load_tables(
            _OneTableFeed(text), None, load_schemas(), store, notices, errors, "", threads
        )
        rows = [tuple(row.values()) for row in store.rows("stop_times.txt")]
    found = [(notice.code, notice.context) for notice in notices.in_order()]
    return rows, found, loads["stop_times.txt"], len(errors.in_order())


def _rows_with_faults_at_every_offset() -> list[str]:
    lines = _clean(8)
    for clean_before_fault in range(6):
        lines += ["too,short", *_clean(clean_before_fault), stop_time(8, stop_sequence="x")]
        lines += [*_clean(5), "", *_clean(7), stop_time(9, stop_id="é"), *_clean(4)]
    return [*lines, "too,short"]


@pytest.mark.parametrize("batch_lines", [2, 3, 4, 8, 5000])
def test_a_split_load_shares_out_batches_without_changing_the_result(monkeypatch, batch_lines):
    text = table_text(_rows_with_faults_at_every_offset())
    monkeypatch.setattr(cleanbatches, "BATCH_LINES", batch_lines)
    monkeypatch.setattr(cleanbatches, "FAULTY_BATCH_LINES", batch_lines)
    monkeypatch.setattr(parallel_load, "get_context", lambda _: _InProcessContext)
    monkeypatch.setattr(parallel_load, "_sizes", lambda *_: {"stop_times.txt": 2**40})
    monkeypatch.setattr("gtfs_validator.container.open_feed", lambda _: _OneTableFeed(text))
    whole = _loaded(text, threads=1)
    faults = ["invalid_row_length", "invalid_integer", "non_ascii_or_non_printable_char"]
    assert [code for code, _ in whole[1]] == [*faults * 6, "invalid_row_length"]
    assert _loaded(text, threads=WORKERS) == whole
