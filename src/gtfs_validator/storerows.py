from __future__ import annotations

import sqlite3
from collections.abc import Collection, Iterator, Mapping, Sequence

from gtfs_validator.storecodec import ROW_NUMBER_COLUMN, quote_identifier
from gtfs_validator.table_status import TableLoad


class RowShape:
    def __init__(self, stored: Sequence[str], declared: Collection[str] | None) -> None:
        self.names = tuple(
            name
            for name in stored
            if declared is None or name == ROW_NUMBER_COLUMN or name in declared
        )
        self._template: dict = dict.fromkeys(stored)

    def select_list(self, alias: str = "") -> str:
        prefix = f"{alias}." if alias else ""
        return ", ".join(f"{prefix}{quote_identifier(name)}" for name in self.names)

    def select_columns(self, names: Sequence[str]) -> str:
        return ", ".join(
            quote_identifier(name) if name in self.names else "NULL" for name in names
        )

    def full_rows(self, narrow_rows: Iterator[tuple]) -> Iterator[dict]:
        blank_row = self._template.copy
        names = self.names
        for values in narrow_rows:
            row = blank_row()
            row.update(zip(names, values, strict=True))
            yield row


class RowReads:
    _connection: sqlite3.Connection

    def __init__(self) -> None:
        self._declared: dict[str, frozenset[str]] = {}
        self._shapes: dict[str, RowShape] = {}

    def declare_columns(self, filename: str, columns: Collection[str]) -> None:
        self._declared[filename] = frozenset(columns)
        self._shapes.pop(filename, None)

    def declare_loaded_columns(self, loads: Mapping[str, TableLoad]) -> None:
        for filename, load in loads.items():
            self.declare_columns(filename, load.columns)

    def declares(self, filename: str, column: str) -> bool:
        return column in self._shape(filename).names

    def _forget_shape(self, filename: str) -> None:
        self._declared.pop(filename, None)
        self._shapes.pop(filename, None)

    def _shape(self, filename: str) -> RowShape:
        shape = self._shapes.get(filename)
        if shape is None:
            stored = self._connection.execute(f"PRAGMA table_info({quote_identifier(filename)})")
            shape = RowShape([column[1] for column in stored], self._declared.get(filename))
            self._shapes[filename] = shape
        return shape

    def _select(
        self, filename: str, clauses: str, params: tuple = (), alias: str = ""
    ) -> Iterator[dict]:
        shape = self._shape(filename)
        cursor = self._connection.cursor()
        cursor.row_factory = None
        source = f"{quote_identifier(filename)} {alias}"
        cursor.execute(
            f"SELECT {shape.select_list(alias)} FROM {source} {clauses}",  # noqa: S608
            params,
        )
        return shape.full_rows(cursor)
