from __future__ import annotations

import bisect
import codecs
import io
from collections.abc import Iterator

from gtfs_validator.javaio import BUFFER_SIZE, JavaInputStream, JavaStreamError
from gtfs_validator.javatext import utf16_length
from gtfs_validator.lineendings import LineEndingFinding, LineEndingInspector

UNIVOCITY_BUFFER_UNITS = 1024 * 1024
UTF8_BOM = codecs.BOM_UTF8
_BOM_LENGTH = len(UTF8_BOM)


def _decode_into(data: bytes, space: int, final: bool) -> tuple[str, int, bool]:
    if not data:
        return "", 0, False
    if data.isascii():
        taken = min(len(data), space)
        return data[:taken].decode("ascii"), taken, taken < len(data)
    text, used = codecs.utf_8_decode(data, "replace", final)
    if utf16_length(text) <= space:
        return text, used, False
    low, high = 0, len(data)
    while low < high:
        middle = (low + high + 1) // 2
        if utf16_length(codecs.utf_8_decode(data[:middle], "replace", False)[0]) <= space:
            low = middle
        else:
            high = middle - 1
    text, used = codecs.utf_8_decode(data[:low], "replace", False)
    return text, used, True


class _InspectedBomStream:
    def __init__(self, stream: JavaInputStream, inspector: LineEndingInspector) -> None:
        self._stream = stream
        self._inspector = inspector
        self._first = b""

    def _byte(self) -> int:
        value = self._stream.read_byte()
        if value < 0:
            self._inspector.saw_eof = True
        else:
            self._inspector.feed(bytes((value,)))
        return value

    def read_bom(self) -> None:
        head = bytearray()
        for _ in range(_BOM_LENGTH):
            value = self._byte()
            if value < 0:
                break
            head.append(value)
        if bytes(head) == UTF8_BOM:
            self._first = b""
        else:
            self._first = bytes(head)

    def jread(self, size: int) -> bytes:
        first = self._first[:size]
        self._first = self._first[len(first) :]
        rest = size - len(first)
        second = self._stream.jread(rest) if rest > 0 else b""
        if second:
            self._inspector.feed(second)
        elif rest > 0:
            self._inspector.saw_eof = True
        return first + second

    def available(self) -> int:
        return self._stream.available()


class _StreamDecoder:
    def __init__(self, source: _InspectedBomStream) -> None:
        self._source = source
        self._pending = b""

    def _in_ready(self) -> bool:
        try:
            return self._source.available() > 0
        except JavaStreamError:
            return False

    def ready(self) -> bool:
        return bool(self._pending) or self._in_ready()

    def read(self, space: int) -> str | None:
        parts: list[str] = []
        units = 0
        eof = False
        while True:
            text, used, overflow = _decode_into(self._pending, space - units, eof)
            if used:
                self._pending = self._pending[used:]
            if text:
                parts.append(text)
                units += utf16_length(text)
            if overflow or eof or units >= space:
                break
            if units > 0 and not self._in_ready():
                break
            chunk = self._source.jread(BUFFER_SIZE - len(self._pending))
            if chunk:
                self._pending += chunk
                continue
            eof = True
            if units == 0 and not self._pending:
                break
        if units == 0 and eof:
            return None
        return "".join(parts)


class _BufferedReader:
    def __init__(self, decoder: _StreamDecoder) -> None:
        self._decoder = decoder
        self._buffer = ""
        self._next = 0
        self._carried = 0

    def _fill(self) -> None:
        text = self._decoder.read(BUFFER_SIZE)
        if text is not None:
            self._buffer = text
            self._next = 0

    def _read1(self, space: int) -> tuple[str, int] | None:
        if self._carried:
            self._carried = 0
            return "", 1
        if self._next >= len(self._buffer):
            if space >= BUFFER_SIZE:
                text = self._decoder.read(space)
                return None if text is None else (text, utf16_length(text))
            self._fill()
            if self._next >= len(self._buffer):
                return None
        if self._buffer.isascii():
            end = min(len(self._buffer), self._next + space)
            text = self._buffer[self._next : end]
            self._next = end
            return text, len(text)
        end = self._next
        units = 0
        while end < len(self._buffer) and units < space:
            width = 2 if ord(self._buffer[end]) > 0xFFFF else 1
            if units + width > space:
                self._carried = 1
                width = 1
            units += width
            end += 1
        text = self._buffer[self._next : end]
        self._next = end
        return text, units

    def read(self, space: int) -> tuple[str, int] | None:
        first = self._read1(space)
        if first is None:
            return None
        parts = [first[0]]
        units = first[1]
        while units < space and self._decoder.ready():
            more = self._read1(space - units)
            if more is None:
                break
            parts.append(more[0])
            units += more[1]
        return "".join(parts), units


class UnivocityInput:
    def __init__(self, stream: JavaInputStream, inspector: LineEndingInspector) -> None:
        self.inspector = inspector
        self._bytes = _InspectedBomStream(stream, inspector)
        self._reader = _BufferedReader(_StreamDecoder(self._bytes))
        self.units = 0
        self.fill_starts: list[int] = []
        self._fill_extents: list[int] = []

    def open(self) -> None:
        self._bytes.read_bom()

    def next_fill(self) -> str | None:
        start = self.units
        fill = self._reader.read(UNIVOCITY_BUFFER_UNITS)
        self.fill_starts.append(start)
        self._fill_extents.append(self.inspector.offset)
        if fill is None:
            return None
        self.units += fill[1]
        return fill[0]

    def extent_after(self, units: int) -> int:
        index = bisect.bisect_right(self.fill_starts, units) - 1
        return self._fill_extents[max(index, 0)] if self._fill_extents else 0

    def line_ending_finding(self, stopped_at: int | None) -> LineEndingFinding | None:
        if stopped_at is None:
            return self.inspector.at_end_of_input()
        return self.inspector.within(self.extent_after(stopped_at))


class ReadInterrupted(Exception):
    def __init__(self, partial: str, units: int, failure: JavaStreamError) -> None:
        super().__init__(failure.java_message)
        self.partial = partial
        self.units = units
        self.failure = failure


class FillLines:
    def __init__(self, source: UnivocityInput) -> None:
        self._source = source
        self._within_fill: list[str] = []
        self._next = 0

    def upcoming(self, count: int) -> list[str]:
        return self._within_fill[self._next : self._next + count]

    def skip(self, count: int) -> None:
        self._next += count

    def __iter__(self) -> Iterator[str]:
        source = self._source
        pending: list[str] = []
        held: str | None = None
        while True:
            try:
                fill = source.next_fill()
            except JavaStreamError as failure:
                partial = held if held is not None else "".join(pending)
                raise ReadInterrupted(partial, source.units, failure) from None
            if held is not None:
                yield held
                held = None
            if fill is None:
                if pending:
                    yield "".join(pending)
                return
            if "\n" not in fill:
                pending.append(fill)
                continue
            lines = io.StringIO(fill, newline="\n").readlines()
            if pending:
                lines[0] = "".join(pending) + lines[0]
            last = lines.pop()
            if last.endswith("\n"):
                pending = []
                held = last
            else:
                pending = [last]
            self._within_fill = lines
            self._next = 0
            while self._next < len(lines):
                line = lines[self._next]
                self._next += 1
                yield line
