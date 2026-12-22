from __future__ import annotations

from collections.abc import Iterator

from gtfs_validator.cleanbatches import CleanBatch, CleanBatches
from gtfs_validator.javatext import trim
from gtfs_validator.notices import NoticeContainer
from gtfs_validator.parsefailure import ParseFailure, ParserState
from gtfs_validator.table_status import TableLoad, TableStatus

Record = tuple[list[str], str]


def is_skipped_line(text: str) -> bool:
    return not trim(text) and text.endswith("\n")


class ParseStop:
    def __init__(self) -> None:
        self.units: int | None = None


def fetched_one_ahead(
    records: Iterator[Record],
    filename: str,
    notices: NoticeContainer,
    load: TableLoad,
    stop: ParseStop,
    header: list[str],
    cap: int,
    one_ahead: bool,
    batches: CleanBatches | None,
) -> Iterator[Record | CleanBatch]:
    pending: Record | None = None
    records_before = 0
    while True:
        batch = batches.take() if batches is not None else None
        if batch is not None:
            if pending is not None:
                yield pending
            yield batch
            records_before += batch.row_count + 1
            pending = batch.held_back
            continue
        try:
            following = next(records)
        except StopIteration:
            if pending is not None:
                yield pending
            return
        except ParseFailure as failure:
            notices.add(failure.notice(filename, ParserState(records_before, header, cap)))
            load.fail(TableStatus.UNPARSABLE_ROWS)
            stop.units = failure.stop_units
            return
        if pending is not None:
            yield pending
        if not is_skipped_line(following[1]):
            records_before += 1
        pending = following
        if not one_ahead:
            yield pending
            pending = None
