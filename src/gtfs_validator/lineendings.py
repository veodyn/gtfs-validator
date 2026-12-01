from __future__ import annotations

from dataclasses import dataclass

from gtfs_validator.notices import Notice, Severity

CR = "CR"
CRCRLF = "CRCRLF"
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
