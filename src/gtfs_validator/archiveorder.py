from __future__ import annotations

import sys
from collections.abc import Iterable
from operator import itemgetter

from gtfs_validator.notices import LoadPlace, LoadStage, Notice, NoticeContainer

HEADER_ROW = 0
AFTER_EVERY_ROW = sys.maxsize
ENTITY_VALIDATOR_TURN = 0
PARSER_TURN = 1

HEADER_POSITION = (HEADER_ROW, 0)
ROWS_ENDED_POSITION = (AFTER_EVERY_ROW, 0)
INDEX_POSITION = (AFTER_EVERY_ROW, 1)
TABLE_POSITION = (AFTER_EVERY_ROW, 2)
STREAM_CLOSED_POSITION = (AFTER_EVERY_ROW, 3)

ROWLESS_POSITIONS = {
    "csv_parsing_failed": ROWS_ENDED_POSITION,
    "too_many_rows": ROWS_ENDED_POSITION,
    "empty_required_file": ROWS_ENDED_POSITION,
    "invalid_line_ending": STREAM_CLOSED_POSITION,
}
ENTITY_VALIDATOR_CODES_EMITTED_BY_TYPING = frozenset(
    {
        "mixed_case_recommended_field",
        "start_and_end_range_equal",
        "start_and_end_range_out_of_order",
        "invalid_currency_amount",
    }
)

Position = tuple[int, int]


def _position(notice: Notice, stage: LoadStage) -> Position:
    if stage is LoadStage.INDEX:
        return INDEX_POSITION
    if stage is LoadStage.TABLE:
        return TABLE_POSITION
    row = notice.context.get("csvRowNumber")
    if row is None:
        return ROWLESS_POSITIONS.get(notice.code, HEADER_POSITION)
    if stage is LoadStage.ENTITY or notice.code in ENTITY_VALIDATOR_CODES_EMITTED_BY_TYPING:
        return (row, ENTITY_VALIDATOR_TURN)
    return (row, PARSER_TURN)


class ArchiveOrderedNotices(NoticeContainer):
    def __init__(self, destination: NoticeContainer, archive_order: Iterable[str]) -> None:
        super().__init__(
            destination.max_total, destination.max_per_type, destination.max_exports_per_type
        )
        self._destination = destination
        self._by_table: dict[str, list[tuple[Position, Notice]]] = {
            filename: [] for filename in archive_order
        }

    def merge(self, other: NoticeContainer) -> None:
        self._tally(other)
        for notice in other.in_order():
            if self._claim_retention(notice.retention_key):
                self._retain(notice)

    def merge_at(self, place: LoadPlace, other: NoticeContainer) -> None:
        self._tally(other)
        for notice in other.in_order():
            if self._claim_retention((notice.mapping_key, place)):
                self._retain_at(place, notice)

    def _retain(self, notice: Notice) -> None:
        if notice.place is None:
            super()._retain(notice)
        else:
            self._retain_at(notice.place, notice)

    def _retain_at(self, place: LoadPlace, notice: Notice) -> None:
        table = self._by_table.setdefault(place.filename, [])
        table.append((_position(notice, place.stage), notice))

    def release(self) -> None:
        across_tables = self._notices
        self._notices = []
        for table in self._by_table.values():
            table.sort(key=itemgetter(0))
            self._notices.extend(notice for _, notice in table)
        self._notices.extend(across_tables)
        self._destination.merge(self)
