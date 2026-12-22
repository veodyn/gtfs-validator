"""Univocity's per-column character cap, and the offsets its exception reports.

`CsvParserSettings.setMaxCharsPerColumn` defaults to 4,096 and `areas.txt` overrides it to
unlimited, because a WKT polygon in the experimental `wkt` column can be far longer. Exceeding it
throws a `TextParsingException`, which becomes `csv_parsing_failed` and leaves the table with no
entities.

Six probes pin the semantics, and the first version of this file got four of them wrong:

| Probe | charIndex | line | parsedContent |
|---|---|---|---|
| 4,097-character header cell | 4097 | 0 | 4,096 characters |
| 4,097 characters unquoted | field start + 4097 | 1 | 4,096 characters |
| 4,097 characters quoted | one *more*, the opening quote is not content | 1 | 4,096 characters |
| quoted, split across two lines | 4137 | **2** | both halves, newline included |
| quoted with a doubled `""` | one more again | 1 | one quote, not two |
| 2,049 astral characters | 4136 | 1 | **2,048** characters |

So four rules, none of which a plain reading suggests:

- **The cap counts UTF-16 units, not characters.** 2,049 emoji are 4,098 units and overflow a
  4,096 cap while being only 2,049 Python characters. This is the fifth defect in this project
  from counting code points where Java counts units, and there is a standing note about it.
- **`charIndex` is the overflowing character's offset plus one**, in UTF-16 units. Expressing it
  as "field start + cap + 1" happens to be the same number for a plain unquoted field and is
  wrong for every other shape.
- **A quote is not content.** The opening quote advances the offset without counting, and a
  doubled `""` inside a quoted field is one content character, a single quote, that consumes two.
- **A newline inside a quoted field is content**, and the line index follows the physical line
  where parsing stopped rather than where the row began.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Iterator
from enum import Enum

from gtfs_validator.csvquoting import is_cleanly_quoted
from gtfs_validator.javareader import ReadInterrupted
from gtfs_validator.javatext import TRIM_CEILING, trim, utf16_length
from gtfs_validator.parsefailure import (
    UNESCAPED_QUOTE_HEADLINE,
    ColumnTooLong,
    ReadFailure,
    UnescapedQuote,
    unexpected_character_headline,
)
from gtfs_validator.univocityappender import (
    AppenderArrays,
    high_surrogate,
    index_of_unit,
    plain_slow_field,
)

DEFAULT_MAX_CHARS_PER_COLUMN = 4096
UNLIMITED = -1
MAX_HEADER_CHARS = 1024
_QUOTE = '"'
_DELIMITER = ","
_ROW_BREAK = "\n"
_QUOTE_BEFORE_CRLF = '"\r\n'
_QUOTED_FIELD = re.compile(r'"[^"]*"')


class _Field(Enum):
    START = 0
    BARE = 1
    QUOTED = 2
    QUOTE_SEEN = 3
    AFTER_CLOSE = 4


_IN_QUOTES = (_Field.QUOTED, _Field.QUOTE_SEEN)
_NO_BOUNDARIES: frozenset[int] = frozenset()


class ColumnCapScanner:
    def __init__(
        self,
        cap: int = DEFAULT_MAX_CHARS_PER_COLUMN,
        lenient_quotes: bool = False,
        fill_starts: list[int] | None = None,
    ) -> None:
        self.cap = cap
        self.lenient_quotes = lenient_quotes
        self._offset = 0
        self._line_index = 0
        self._state = _Field.START
        self._in_header = True
        self._row_has_content = False
        self._column_index = 0
        self._length = 0
        self._content: list[str] = []
        self._fill_starts = fill_starts if fill_starts is not None else []
        self._next_fill = 0
        self._appenders = AppenderArrays(cap)
        self._slow = False

    def scan(self, lines: Iterable[str]) -> Iterator[str]:
        fill_starts = self._fill_starts
        try:
            for line in lines:
                units = utf16_length(line)
                end = self._offset + units
                boundaries = (
                    self._boundaries_through(end)
                    if self._next_fill < len(fill_starts) and fill_starts[self._next_fill] <= end
                    else _NO_BOUNDARIES
                )
                if self._skippable(line, units):
                    if self._in_header and trim(line):
                        self._in_header = False
                    if boundaries:
                        self._plain_boundaries(line, boundaries)
                elif not boundaries and self._closes_every_quote(line, units):
                    self._in_header = False
                    if line.endswith(_QUOTE_BEFORE_CRLF):
                        self._keep_last_quoted_field(line)
                else:
                    self._examine(line, boundaries)
                self._offset = end
                self._line_index += 1
                yield line
        except ReadInterrupted as interrupted:
            self._interrupt(interrupted)

    def _boundaries_through(self, end: int) -> set[int]:
        found = set()
        while (
            self._next_fill < len(self._fill_starts) and self._fill_starts[self._next_fill] <= end
        ):
            boundary = self._fill_starts[self._next_fill]
            if boundary > self._offset:
                found.add(boundary - 1)
            self._next_fill += 1
        return found

    def _plain_boundaries(self, line: str, boundaries: frozenset[int] | set[int]) -> None:
        for unit in sorted(boundaries):
            slow = plain_slow_field(line, index_of_unit(line, unit - self._offset))
            if slow is not None:
                self._appenders.write(*slow)

    def _interrupt(self, interrupted: ReadInterrupted) -> None:
        partial = interrupted.partial
        self._examine(partial[:-1], self._boundaries_through(interrupted.units - 1))
        last = partial[-1:]
        column = self._column_index
        if self._closed_by_fast_path(last):
            column += 1
            content = ""
        else:
            content = "".join(self._content) if self._holds_content(last) else ""
        if last and self._offset + utf16_length(partial) == interrupted.units:
            content += high_surrogate(last)
        failure = interrupted.failure
        raise ReadFailure(
            interrupted.units,
            column,
            self._line_index,
            content,
            self._appenders.snapshot(column, content),
            failure,
        )

    def _closed_by_fast_path(self, last: str) -> bool:
        return (
            self._state is _Field.QUOTE_SEEN and not self._slow and last in (_DELIMITER, _ROW_BREAK)
        )

    def _holds_content(self, last: str) -> bool:
        if self._state is _Field.BARE:
            return last != _DELIMITER
        return bool(last) and self._state in _IN_QUOTES

    def _mark_boundary(self, character: str) -> None:
        state = self._state
        if state is _Field.START:
            slow = character > TRIM_CEILING and character != _DELIMITER
        elif state is _Field.BARE:
            slow = character != _DELIMITER
        elif state is _Field.QUOTE_SEEN:
            slow = character not in (_DELIMITER, _ROW_BREAK)
        else:
            slow = True
        self._slow = self._slow or slow

    def _skippable(self, line: str, units: int) -> bool:
        return (
            self._state not in _IN_QUOTES
            and _QUOTE not in line
            and (self.cap == UNLIMITED or units <= self.cap)
        )

    def _closes_every_quote(self, line: str, units: int) -> bool:
        return (
            self._state is _Field.START
            and (self.cap == UNLIMITED or units <= self.cap)
            and is_cleanly_quoted(line)
        )

    def _keep_last_quoted_field(self, line: str) -> None:
        closing = len(line) - len(_QUOTE_BEFORE_CRLF)
        opening = line.rfind(_QUOTE, 0, closing)
        column = _QUOTED_FIELD.sub("", line).count(_DELIMITER)
        self._appenders.write(column, line[opening + 1 : closing])

    def _examine(self, line: str, boundaries: frozenset[int] | set[int]) -> None:
        offset = self._offset
        for character in line:
            width = utf16_length(character)
            if offset in boundaries or (width == 2 and offset + 1 in boundaries):
                self._mark_boundary(character)
            self._step(character, offset)
            offset += width

    def _step(self, character: str, offset: int) -> None:
        state = self._state
        if state is _Field.QUOTED:
            if character == _QUOTE:
                self._state = _Field.QUOTE_SEEN
            else:
                self._slow = self._slow or character == _ROW_BREAK
                self._take(character, offset)
        elif state is _Field.QUOTE_SEEN:
            self._after_quote(character, offset)
        elif state is _Field.AFTER_CLOSE:
            self._after_close(character, offset)
        elif character == _DELIMITER:
            self._end_field()
        elif character == _ROW_BREAK:
            self._end_row()
        elif state is _Field.BARE:
            self._take(character, offset)
        elif character <= TRIM_CEILING and not self._in_header:
            return
        elif character == _QUOTE:
            self._row_has_content = True
            self._state = _Field.QUOTED
        else:
            self._state = _Field.BARE
            self._take(character, offset)

    def _after_quote(self, character: str, offset: int) -> None:
        if character == _QUOTE:
            self._slow = True
            self._state = _Field.QUOTED
            self._take(_QUOTE, offset)
        elif character == _DELIMITER:
            self._end_field()
        elif character == _ROW_BREAK:
            self._end_row()
        elif character <= TRIM_CEILING:
            self._slow = True
            self._state = _Field.AFTER_CLOSE
        else:
            self._fail_on_stray_quote(character, offset, UNESCAPED_QUOTE_HEADLINE)

    def _after_close(self, character: str, offset: int) -> None:
        if character == _DELIMITER:
            self._end_field()
        elif character == _ROW_BREAK:
            self._end_row()
        elif character > TRIM_CEILING:
            self._fail_on_stray_quote(character, offset, unexpected_character_headline(character))

    def _fail_on_stray_quote(self, character: str, offset: int, headline: str) -> None:
        if self.lenient_quotes:
            self._state = _Field.BARE
            self._take(character, offset)
            return
        raise UnescapedQuote(
            offset + 1, self._column_index, self._line_index, "".join(self._content), headline
        )

    def _start_field(self) -> None:
        self._state = _Field.START
        self._length = 0
        self._content = []
        self._slow = False

    def _keep_slow_content(self) -> None:
        if self._slow:
            self._appenders.write(self._column_index, "".join(self._content))

    def _end_field(self) -> None:
        self._keep_slow_content()
        self._row_has_content = True
        self._column_index += 1
        self._start_field()

    def _end_row(self) -> None:
        self._keep_slow_content()
        if self._row_has_content:
            self._in_header = False
        self._row_has_content = False
        self._column_index = 0
        self._start_field()

    def _take(self, character: str, offset: int) -> None:
        self._length += utf16_length(character)
        if character > TRIM_CEILING:
            self._row_has_content = True
        if self.cap == UNLIMITED or self._length <= self.cap:
            self._content.append(character)
            return
        raise ColumnTooLong(
            offset + 1, self._column_index, self._line_index, "".join(self._content), self.cap
        )


def truncate_header(header: list[str]) -> list[str]:
    return ["" if utf16_length(cell) > MAX_HEADER_CHARS else cell for cell in header]
