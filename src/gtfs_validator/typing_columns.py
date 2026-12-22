from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import NamedTuple

from gtfs_validator.cleanbatches import StoredColumns
from gtfs_validator.cleanlines import Columns
from gtfs_validator.rememberedcells import NeedsRowByRow, RememberedCells
from gtfs_validator.schema import Field, FieldType, Presence, TableSchema
from gtfs_validator.typing_compiled import compiled_cells

ORDERED_AS_STORED = frozenset({FieldType.TIME, FieldType.DATE})


class DeclaredRange(NamedTuple):
    start: str
    end: str
    allow_equal: bool


class RowShare(NamedTuple):
    workers: int = 1
    index: int = 0

    def owns(self, row_number: int) -> bool:
        return row_number % self.workers == self.index

    def first_owned_offset(self, first_row_number: int) -> int:
        return (self.index - first_row_number) % self.workers


EVERY_ROW = RowShare()


class SchemaTyper:
    def __init__(self, schema: TableSchema, country_code: str, share: RowShare = EVERY_ROW) -> None:
        self._schema = schema
        self._country_code = country_code
        self._share = share

    def for_header(self, header: Sequence[str]) -> StoredColumnTyper | None:
        fields = {field.name: field for field in self._schema.fields}
        ranges = _declared_ranges(self._schema, header)
        if (
            any(_warns_when_undeclared(field, header) for field in self._schema.fields)
            or any(field.currency_field for field in self._schema.fields)
            or not all(_ordered_as_stored(fields, declared) for declared in ranges)
        ):
            return None
        cells = dict(compiled_cells(self._schema, self._country_code))
        columns = [
            (position, name, RememberedCells(cells[name], fields[name].type))
            for position, name in enumerate(header)
            if name in fields
        ]
        return StoredColumnTyper(columns, ranges, self._share)


def _warns_when_undeclared(field: Field, header: Sequence[str]) -> bool:
    return field.presence is Presence.RECOMMENDED and field.name not in header


def _declared_ranges(schema: TableSchema, header: Sequence[str]) -> list[DeclaredRange]:
    return [
        DeclaredRange(field.name, *field.end_range)
        for field in schema.fields
        if field.end_range and field.name in header and field.end_range[0] in header
    ]


def _ordered_as_stored(fields: Mapping[str, Field], declared: DeclaredRange) -> bool:
    return ORDERED_AS_STORED.issuperset((fields[declared.start].type, fields[declared.end].type))


class StoredColumnTyper:
    def __init__(
        self,
        columns: Sequence[tuple[int, str, RememberedCells]],
        ranges: Sequence[DeclaredRange],
        share: RowShare,
    ) -> None:
        self._columns = columns
        self._names = [name for _, name, _ in columns]
        self._ranges = ranges
        self._share = share

    def typed(self, columns: Columns, first_row_number: int) -> StoredColumns | None:
        workers = self._share.workers
        offset = self._share.first_owned_offset(first_row_number)
        try:
            stored = {
                name: cells.stored(columns[position][offset::workers])
                for position, name, cells in self._columns
            }
        except NeedsRowByRow:
            return None
        if any(
            _any_out_of_order(stored[declared.start], stored[declared.end], declared.allow_equal)
            for declared in self._ranges
        ):
            return None
        past_last_row = first_row_number + len(columns[0])
        row_numbers = range(first_row_number + offset, past_last_row, workers)
        return StoredColumns(self._names, row_numbers, list(stored.values()))


def _any_out_of_order(starts: list, ends: list, allow_equal: bool) -> bool:
    return any(
        start is not None
        and end is not None
        and (start > end or (start == end and not allow_equal))
        for start, end in set(zip(starts, ends, strict=True))
    )
