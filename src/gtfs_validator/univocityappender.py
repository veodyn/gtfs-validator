from __future__ import annotations

from gtfs_validator.javatext import TRIM_CEILING, utf16_length

EXPANDING_APPENDER_UNITS = 8192
UNLIMITED = -1
SEPARATOR_NOTE = (
    "\nIdentified line separator characters in the parsed content. This may be the cause of "
    "the error. The line separator in your parser settings is set to '[lf]'. Parsed content: "
)
_SEPARATORS = {"\r": "cr", "\n": "lf"}
_DELIMITER = ","
_ROW_BREAK = "\n"


def display_line_separators(text: str) -> str:
    out: list[str] = []
    index = 0
    while index < len(text):
        character = text[index]
        if character not in _SEPARATORS:
            out.append(character)
            index += 1
            continue
        following = text[index + 1] if index + 1 < len(text) else ""
        paired = following in _SEPARATORS and following != character
        label = _SEPARATORS[character] + (_SEPARATORS[following] if paired else "")
        out.append(f"[{label}]{character}{following if paired else ''}")
        index += 2 if paired else 1
    return "".join(out)


class AppenderArrays:
    def __init__(self, cap: int) -> None:
        self._size = EXPANDING_APPENDER_UNITS if cap == UNLIMITED else cap
        self._arrays: dict[int, list[str]] = {}

    def _array(self, column: int) -> list[str]:
        array = self._arrays.get(column)
        return list(array) if array is not None else ["\0"] * self._size

    def write(self, column: int, content: str) -> None:
        array = self._arrays.get(column)
        if array is None:
            array = self._arrays[column] = ["\0"] * self._size
        if len(content) > len(array):
            array.extend("\0" * (len(content) - len(array)))
        array[: len(content)] = content

    def snapshot(self, column: int, live: str) -> str:
        array = self._array(column)
        if len(live) > len(array):
            array.extend("\0" * (len(live) - len(array)))
        array[: len(live)] = live
        return "".join(array)


def separator_note(snapshot: str) -> str:
    if "\n" in snapshot or "\r" in snapshot:
        return SEPARATOR_NOTE + display_line_separators(snapshot)
    return ""


def plain_slow_field(line: str, index: int) -> tuple[int, str] | None:
    if line[index] == _DELIMITER:
        return None
    start = line.rfind(_DELIMITER, 0, index) + 1
    while start < index and line[start] <= TRIM_CEILING and line[start] != _ROW_BREAK:
        start += 1
    if start == index and line[index] <= TRIM_CEILING:
        return None
    ends = (line.find(_DELIMITER, index), line.find(_ROW_BREAK, index))
    end = min((position for position in ends if position >= 0), default=len(line))
    content = line[start:end]
    return (line.count(_DELIMITER, 0, index), content) if content else None


def high_surrogate(character: str) -> str:
    code = ord(character)
    if code <= 0xFFFF:
        return ""
    return chr(0xD800 + ((code - 0x10000) >> 10))


def index_of_unit(line: str, unit: int) -> int:
    if line.isascii():
        return unit
    units = 0
    for index, character in enumerate(line):
        units += utf16_length(character)
        if units > unit:
            return index
    return len(line) - 1
