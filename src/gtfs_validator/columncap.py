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

`message` is **not** reproduced: upstream's is 5.6 KB of univocity's own settings dump. See
a deliberate, measured difference from upstream's message text.
"""

from __future__ import annotations

from collections.abc import Iterable, Iterator
from enum import Enum

from gtfs_validator.javatext import TRIM_CEILING, trim, utf16_length
from gtfs_validator.parsefailure import (
    UNESCAPED_QUOTE_MESSAGE,
    ColumnTooLong,
    UnescapedQuote,
    unexpected_character_message,
)

DEFAULT_MAX_CHARS_PER_COLUMN = 4096
UNLIMITED = -1
MAX_HEADER_CHARS = 1024
_QUOTE = '"'
_DELIMITER = ","
_ROW_BREAK = "\n"


class _Field(Enum):
    START = 0
    BARE = 1
    QUOTED = 2
    QUOTE_SEEN = 3
    AFTER_CLOSE = 4


_IN_QUOTES = (_Field.QUOTED, _Field.QUOTE_SEEN)


class ColumnCapScanner:
    def __init__(self, cap: int = DEFAULT_MAX_CHARS_PER_COLUMN) -> None:
        self.cap = cap
        self._offset = 0
        self._line_index = 0
        self._state = _Field.START
        self._in_header = True
        self._row_has_content = False
        self._column_index = 0
        self._length = 0
        self._content: list[str] = []
        self._pending_whitespace: list[str] = []

    def scan(self, lines: Iterable[str]) -> Iterator[str]:
        for line in lines:
            if self._skippable(line):
                if self._in_header and trim(line):
                    self._in_header = False
            else:
                self._examine(line)
            self._offset += utf16_length(line)
            self._line_index += 1
            yield line

    def _skippable(self, line: str) -> bool:
        return (
            self._state not in _IN_QUOTES
            and _QUOTE not in line
            and (self.cap == UNLIMITED or utf16_length(line) <= self.cap)
        )

    def _examine(self, line: str) -> None:
        offset = self._offset
        for character in line:
            self._step(character, offset)
            offset += utf16_length(character)

    def _step(self, character: str, offset: int) -> None:
        state = self._state
        if state is _Field.QUOTED:
            if character == _QUOTE:
                self._state = _Field.QUOTE_SEEN
            else:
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
            self._take_bare(character, offset)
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
            self._state = _Field.QUOTED
            self._take(_QUOTE, offset)
        elif character == _DELIMITER:
            self._end_field()
        elif character == _ROW_BREAK:
            self._end_row()
        elif character <= TRIM_CEILING:
            self._state = _Field.AFTER_CLOSE
        else:
            raise UnescapedQuote(
                offset + 1,
                self._column_index,
                self._line_index,
                "".join(self._content),
                UNESCAPED_QUOTE_MESSAGE,
            )

    def _after_close(self, character: str, offset: int) -> None:
        if character == _DELIMITER:
            self._end_field()
        elif character == _ROW_BREAK:
            self._end_row()
        elif character > TRIM_CEILING:
            raise UnescapedQuote(
                offset + 1,
                self._column_index,
                self._line_index,
                "".join(self._content),
                unexpected_character_message(character),
            )

    def _start_field(self) -> None:
        self._state = _Field.START
        self._length = 0
        self._content = []
        self._pending_whitespace = []

    def _end_field(self) -> None:
        self._row_has_content = True
        self._column_index += 1
        self._start_field()

    def _end_row(self) -> None:
        if self._row_has_content:
            self._in_header = False
        self._row_has_content = False
        self._column_index = 0
        self._start_field()

    def _take_bare(self, character: str, offset: int) -> None:
        if character <= TRIM_CEILING and not self._in_header:
            self._pending_whitespace.append(character)
            return
        for whitespace in self._pending_whitespace:
            self._take(whitespace, offset)
        self._pending_whitespace = []
        self._take(character, offset)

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
