from __future__ import annotations

from collections.abc import Sequence

from gtfs_validator.columncap import ColumnCapScanner, _Field
from gtfs_validator.csvquoting import QUOTE

QUOTE_BEFORE_CRLF = QUOTE + "\r\n"


class SkippingScanner(ColumnCapScanner):
    @property
    def lines_scanned(self) -> int:
        return self._line_index

    @property
    def is_between_rows(self) -> bool:
        return self._state is _Field.START

    def skip_clean_lines(self, count: int, units: int) -> None:
        self._offset += units
        self._line_index += count

    def keep_last_quoted_fields(
        self, lines: Sequence[str], columns: Sequence[Sequence[str]]
    ) -> None:
        kept = [
            cell
            for cell, line in zip(columns[-1], lines, strict=True)
            if line.endswith(QUOTE_BEFORE_CRLF)
        ]
        for content in writes_still_visible(kept):
            self._appenders.write(len(columns) - 1, content)


def writes_still_visible(contents: Sequence[str]) -> list[str]:
    visible: list[str] = []
    longest_later = -1
    for content in reversed(contents):
        if len(content) > longest_later:
            visible.append(content)
            longest_later = len(content)
    visible.reverse()
    return visible
