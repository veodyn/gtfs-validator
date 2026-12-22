from __future__ import annotations

from collections.abc import Callable, Sequence

from gtfs_validator.schema import FieldType
from gtfs_validator.storecodec import encode

MAX_REMEMBERED_CELLS = 32_768
ANY_ROW = 0


class NeedsRowByRow(Exception):
    pass


class _NoNoticeAllowed:
    def add(self, _: object) -> None:
        raise NeedsRowByRow

    append = add


_NO_NOTICE_ALLOWED = _NoNoticeAllowed()


class RememberedCells(dict):
    __slots__ = ("_cell", "_field_type")

    def __init__(self, cell: Callable, field_type: FieldType) -> None:
        super().__init__()
        self._cell = cell
        self._field_type = field_type

    def __missing__(self, raw: str) -> object:
        try:
            typed = self._cell(raw, ANY_ROW, _NO_NOTICE_ALLOWED, _NO_NOTICE_ALLOWED)
        except Exception as raised:
            raise NeedsRowByRow from raised
        stored = encode(self._field_type, typed)
        if len(self) >= MAX_REMEMBERED_CELLS:
            self.clear()
        self[raw] = stored
        return stored

    def stored(self, cells: Sequence[str]) -> list[object]:
        return list(map(self.__getitem__, cells))
