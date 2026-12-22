from __future__ import annotations

from collections.abc import Iterator, Sequence
from typing import NamedTuple, Protocol

from gtfs_validator.cleanlines import CleanLines, Columns, split_clean_lines
from gtfs_validator.columncap import UNLIMITED
from gtfs_validator.javareader import FillLines
from gtfs_validator.skippingscanner import SkippingScanner

MAX_ROW_NUMBER = 1_000_000_000
BATCH_LINES = 5_000
FAULTY_BATCH_LINES = 50
SHRINK_AFTER_FAULT = 8
LONGEST_WAIT_IN_BATCHES = 32
FEWEST_LINES = 2
FEWEST_COLUMNS = 2


class StoredColumns(NamedTuple):
    names: Sequence[str]
    row_numbers: range
    columns: Sequence[Sequence[object]]

    def tuples(self) -> Iterator[tuple]:
        return zip(self.row_numbers, *self.columns, strict=True)


class CleanBatch(NamedTuple):
    first_row_number: int
    row_count: int
    stored: StoredColumns
    held_back: tuple[list[str], str]


class ColumnTyper(Protocol):
    def typed(self, columns: Columns, first_row_number: int) -> StoredColumns | None: ...


class HeaderTyper(Protocol):
    def for_header(self, header: Sequence[str]) -> ColumnTyper | None: ...


class CleanBatches:
    def __init__(
        self,
        lines: FillLines,
        scanner: SkippingScanner,
        width: int,
        typer: ColumnTyper,
    ) -> None:
        self._lines = lines
        self._scanner = scanner
        self._width = width
        self._typer = typer
        self._row_by_row_until = 0
        self._batch_lines = BATCH_LINES
        self._wait_in_batches = 1

    def take(self) -> CleanBatch | None:
        scanned = self._scanner.lines_scanned
        if scanned < self._row_by_row_until or not self._scanner.is_between_rows:
            return None
        lines = self._lines.upcoming(self._batch_lines)
        if len(lines) < FEWEST_LINES:
            return None
        batch = self._clean_batch(lines, scanned + 1)
        if batch is None:
            self._row_by_row_until = scanned + len(lines) * self._wait_in_batches
            self._wait_in_batches = min(self._wait_in_batches * 2, LONGEST_WAIT_IN_BATCHES)
            self._batch_lines = max(self._batch_lines // SHRINK_AFTER_FAULT, FAULTY_BATCH_LINES)
        else:
            self._wait_in_batches = 1
            self._batch_lines = min(self._batch_lines * 3 // 2, BATCH_LINES)
        return batch

    def _clean_batch(self, lines: list[str], first_row_number: int) -> CleanBatch | None:
        last_row_number = first_row_number + len(lines) - 1
        if last_row_number > MAX_ROW_NUMBER:
            return None
        clean = split_clean_lines(lines, self._width, self._scanner.cap)
        if clean is None:
            return None
        delivered = [column[:-1] for column in clean.columns]
        stored = self._typer.typed(delivered, first_row_number)
        if stored is None:
            return None
        self._pass_over(lines, clean)
        held_back = [column[-1] for column in clean.columns]
        return CleanBatch(first_row_number, len(delivered[0]), stored, (held_back, lines[-1]))

    def _pass_over(self, lines: list[str], clean: CleanLines) -> None:
        self._lines.skip(len(lines))
        self._scanner.skip_clean_lines(len(lines), clean.units)
        if clean.has_quoted_field_before_crlf:
            self._scanner.keep_last_quoted_fields(lines, clean.columns)


def clean_batches(
    lines: FillLines,
    scanner: SkippingScanner,
    header: Sequence[str],
    header_typer: HeaderTyper | None,
) -> CleanBatches | None:
    if header_typer is None or len(header) < FEWEST_COLUMNS or scanner.cap == UNLIMITED:
        return None
    typer = header_typer.for_header(header)
    return None if typer is None else CleanBatches(lines, scanner, len(header), typer)
