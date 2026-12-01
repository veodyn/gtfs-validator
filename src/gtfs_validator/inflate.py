from __future__ import annotations

import zlib

from gtfs_validator.javaio import (
    EOF_EXCEPTION,
    ZIP_EXCEPTION,
    BufferedSource,
    JavaInputStream,
    io_error,
)

INFLATER_INPUT_BYTES = 512
NOWRAP_PADDING = b"\x00"
TRUNCATED_INPUT = "Unexpected end of ZLIB input stream"
UNKNOWN_FORMAT = "Invalid ZLIB data format"


def zlib_message(error: zlib.error) -> str:
    text = str(error)
    _, separator, message = text.partition(": ")
    return message if separator and message else UNKNOWN_FORMAT


class InflaterSource(JavaInputStream):
    def __init__(self, source: BufferedSource) -> None:
        self._source: BufferedSource | None = source
        self._closer = source
        self._padding: bytes | None = NOWRAP_PADDING
        self._inflater = zlib.decompressobj(-zlib.MAX_WBITS)
        self._input = b""
        self._reached_eof = False

    def _next_input(self) -> bytes:
        if self._source is not None:
            chunk = self._source.jread(INFLATER_INPUT_BYTES)
            if chunk:
                return chunk
            self._source = None
        if self._padding is not None:
            chunk, self._padding = self._padding, None
            return chunk
        return b""

    def _fill(self) -> None:
        chunk = self._next_input()
        if not chunk:
            raise io_error(TRUNCATED_INPUT, EOF_EXCEPTION)
        self._input = chunk

    def _inflate(self, size: int) -> bytes:
        if self._inflater.eof:
            return b""
        try:
            produced = self._inflater.decompress(self._input, size)
        except zlib.error as error:
            raise io_error(zlib_message(error), ZIP_EXCEPTION) from None
        self._input = self._inflater.unconsumed_tail
        return produced

    def jread(self, size: int) -> bytes:
        while True:
            produced = self._inflate(size)
            if produced:
                return produced
            if self._inflater.eof:
                self._reached_eof = True
                return b""
            if not self._input:
                self._fill()

    def available(self) -> int:
        if self._reached_eof:
            return 0
        if self._inflater.eof:
            self._reached_eof = True
            return 0
        return 1

    def close(self) -> None:
        self._closer.close()
