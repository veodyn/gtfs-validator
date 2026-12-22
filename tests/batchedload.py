from __future__ import annotations

from dataclasses import dataclass, field, replace

from gtfs_validator import cleanbatches
from gtfs_validator.javaio import JavaInputStream, io_error
from gtfs_validator.loading import _load_table
from gtfs_validator.notices import NoticeContainer
from gtfs_validator.schema import TableSchema, load_schemas
from gtfs_validator.store import FeedStore

SMALL_BATCH_LINES = 4
STOP_TIMES = "stop_times.txt"
STOP_TIMES_HEADER = "trip_id,arrival_time,departure_time,stop_id,stop_sequence"


class _Stream(JavaInputStream):
    def __init__(self, data: bytes, fails_at_end: bool) -> None:
        self._data = data
        self._fails_at_end = fails_at_end

    def jread(self, size: int) -> bytes:
        chunk, self._data = self._data[:size], self._data[size:]
        if not chunk and self._fails_at_end:
            raise io_error("boom")
        return chunk

    def available(self) -> int:
        return len(self._data)


class TextFeed:
    def __init__(self, text: str, fails_at_end: bool = False) -> None:
        self._text = text
        self._fails_at_end = fails_at_end

    def is_readable(self, _filename: str) -> bool:
        return True

    def open_table(self, _filename: str) -> _Stream:
        return _Stream(self._text.encode(), self._fails_at_end)

    def close(self) -> None:
        pass


@dataclass
class Outcome:
    rows: list[tuple]
    notices: list[tuple]
    status: str
    columns: list[str]
    rows_in_batches: set[int] = field(compare=False)
    offered_lines: list[int] = field(compare=False)

    def codes(self) -> list[str]:
        return [code for code, _ in self.notices]


def stop_time(number: int, **changed: str) -> str:
    cells = {
        "trip_id": "T1",
        "arrival_time": f"08:{number:02d}:00",
        "departure_time": f"08:{number:02d}:30",
        "stop_id": f"S{number}",
        "stop_sequence": str(number),
        **changed,
    }
    return ",".join(cells.values())


def table_text(lines: list[str], header: str = STOP_TIMES_HEADER, end: str = "\n") -> str:
    return "".join(line + end for line in (header, *lines))


def quoted(line: str) -> str:
    return ",".join(f'"{cell}"' for cell in line.split(","))


def load(
    monkeypatch,
    text: str,
    table: str = STOP_TIMES,
    *,
    fails_at_end: bool = False,
    cap: int | None = None,
    batch_lines: int = SMALL_BATCH_LINES,
    faulty_batch_lines: int | None = None,
    schema: TableSchema | None = None,
) -> Outcome:
    schema = schema or load_schemas()[table]
    if cap is not None:
        schema = replace(schema, max_chars_per_column=cap)
    batched: set[int] = set()
    offered: list[int] = []
    clean_batch = cleanbatches.CleanBatches._clean_batch

    def recorded(self, lines, first_row_number):
        offered.append(len(lines))
        batch = clean_batch(self, lines, first_row_number)
        if batch is not None:
            batched.update(range(first_row_number, first_row_number + batch.row_count))
        return batch

    with monkeypatch.context() as patched, FeedStore.open() as store:
        patched.setattr(cleanbatches, "BATCH_LINES", batch_lines)
        patched.setattr(cleanbatches, "FAULTY_BATCH_LINES", faulty_batch_lines or batch_lines)
        patched.setattr(cleanbatches.CleanBatches, "_clean_batch", recorded)
        notices = NoticeContainer()
        outcome = _load_table(TextFeed(text, fails_at_end), schema, store, notices, "")
        rows = [tuple(row.values()) for row in store.rows(schema.filename)]
    found = [(notice.code, notice.context) for notice in notices.in_order()]
    return Outcome(rows, found, outcome.status.value, sorted(outcome.columns), batched, offered)


def load_row_by_row(monkeypatch, text: str, table: str = STOP_TIMES, **options) -> Outcome:
    with monkeypatch.context() as patched:
        patched.setattr(cleanbatches.CleanBatches, "take", lambda _: None)
        outcome = load(patched, text, table, **options)
    assert not outcome.rows_in_batches
    return outcome


def load_both_ways(monkeypatch, text: str, table: str = STOP_TIMES, **options) -> Outcome:
    batched = load(monkeypatch, text, table, **options)
    assert batched == load_row_by_row(monkeypatch, text, table, **options)
    return batched
