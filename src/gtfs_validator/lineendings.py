from __future__ import annotations

import codecs
import io
import zipfile
from dataclasses import dataclass
from typing import IO

from gtfs_validator.javatext import utf16_length
from gtfs_validator.notices import Notice, Severity

CR = "CR"
CRCRLF = "CRCRLF"
DECODER_READ_BYTES = 8192
UNIVOCITY_BUFFER_UNITS = 1024 * 1024
INFLATER_READ_SLACK_BYTES = 8192
_UTF8_BOM = codecs.BOM_UTF8
_CARRIAGE_RETURN = 13
_LINE_FEED = 10


@dataclass(frozen=True)
class LineEndingFinding:
    row_number: int
    line_ending: str
    decisive_offset: int

    def notice(self, filename: str) -> Notice:
        return Notice(
            "invalid_line_ending",
            Severity.ERROR,
            {"filename": filename, "rowNumber": self.row_number, "lineEnding": self.line_ending},
        )


class LineEndingInspector:
    def __init__(self) -> None:
        self.offset = 0
        self.saw_eof = False
        self.finding: LineEndingFinding | None = None
        self._line = 1
        self._pending_crs = 0

    def feed(self, chunk: bytes) -> None:
        if self.finding is None and chunk:
            self._inspect(chunk)
        self.offset += len(chunk)

    def at_end_of_input(self) -> LineEndingFinding | None:
        if self.finding is None and self.saw_eof and self._pending_crs:
            self.finding = LineEndingFinding(self._line, CR, self.offset)
        return self.finding

    def within(self, extent: int) -> LineEndingFinding | None:
        if self.finding is not None and self.finding.decisive_offset < extent:
            return self.finding
        return None

    def _inspect(self, chunk: bytes) -> None:
        start = self._resolve_pending(chunk)
        if start is None:
            return
        body = chunk[start:]
        core = body.rstrip(b"\r")
        if core.count(b"\r") == core.count(b"\r\n"):
            self._line += core.count(b"\n")
        elif self._scan_for_first(core, self.offset + start):
            return
        self._pending_crs = len(body) - len(core)

    def _resolve_pending(self, chunk: bytes) -> int | None:
        if not self._pending_crs:
            return 0
        index = 0
        while index < len(chunk) and chunk[index] == _CARRIAGE_RETURN:
            self._pending_crs += 1
            index += 1
        if index == len(chunk):
            return None
        if chunk[index] != _LINE_FEED:
            self._mark(self._line, CR, self.offset + index)
            return None
        if self._pending_crs > 1:
            self._mark(self._line, CRCRLF, self.offset + index)
            return None
        self._pending_crs = 0
        self._line += 1
        return index + 1

    def _scan_for_first(self, core: bytes, base: int) -> bool:
        position = core.find(b"\r")
        while position != -1:
            run_end = position
            while core[run_end] == _CARRIAGE_RETURN:
                run_end += 1
            line = self._line + core.count(b"\n", 0, position)
            if core[run_end] != _LINE_FEED:
                self._mark(line, CR, base + run_end)
                return True
            if run_end - position > 1:
                self._mark(line, CRCRLF, base + run_end)
                return True
            position = core.find(b"\r", run_end + 1)
        self._line += core.count(b"\n")
        return False

    def _mark(self, line: int, line_ending: str, decisive_offset: int) -> None:
        self.finding = LineEndingFinding(line, line_ending, decisive_offset)
        self._pending_crs = 0


class InspectedStream(io.BufferedIOBase):
    def __init__(self, raw: IO[bytes], inspector: LineEndingInspector) -> None:
        super().__init__()
        self._raw = raw
        self.inspector = inspector

    def readable(self) -> bool:
        return True

    def read(self, size: int | None = -1) -> bytes:
        return self._seen(self._raw.read(size), size)

    def read1(self, size: int = -1) -> bytes:
        return self._seen(self._raw.read1(size), size)

    def drain_to(self, extent: int) -> None:
        while self.inspector.finding is None and self.inspector.offset < extent:
            chunk = self._raw.read(min(1 << 16, extent - self.inspector.offset))
            if not chunk:
                return
            self.inspector.feed(chunk)

    def _seen(self, chunk: bytes, size: int | None) -> bytes:
        if chunk:
            self.inspector.feed(chunk)
        elif size != 0:
            self.inspector.saw_eof = True
        return chunk


def inspected_extent(feed, filename: str, units_consumed: int) -> int:
    compress_type = feed.compress_type(filename)
    if compress_type == zipfile.ZIP_STORED:
        return _rounded_up(_byte_end_of_units(feed, filename, units_consumed))
    fills = -(-units_consumed // UNIVOCITY_BUFFER_UNITS)
    end = _rounded_up(_byte_end_of_units(feed, filename, fills * UNIVOCITY_BUFFER_UNITS))
    return end + (INFLATER_READ_SLACK_BYTES if compress_type is not None else 0)


def _rounded_up(offset: int) -> int:
    return -(-offset // DECODER_READ_BYTES) * DECODER_READ_BYTES


def _byte_end_of_units(feed, filename: str, units: int) -> int:
    with feed.open_table(filename) as raw:
        head = raw.read(len(_UTF8_BOM))
        offset = len(_UTF8_BOM) if head == _UTF8_BOM else 0
        pending = head[offset:]
        decoder = codecs.getincrementaldecoder("utf-8")("replace")
        counted = 0
        while True:
            chunk = pending or raw.read(DECODER_READ_BYTES)
            pending = b""
            if not chunk:
                return offset
            state = decoder.getstate()
            decoded = utf16_length(decoder.decode(chunk))
            if counted + decoded < units:
                counted += decoded
                offset += len(chunk)
                continue
            decoder.setstate(state)
            for index in range(len(chunk)):
                counted += utf16_length(decoder.decode(chunk[index : index + 1]))
                if counted >= units:
                    return offset + index + 1
