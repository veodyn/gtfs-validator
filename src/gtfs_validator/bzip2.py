from __future__ import annotations

import bz2
from collections.abc import Callable

from gtfs_validator.bzip2port import CommonsBzip2
from gtfs_validator.javaio import BufferedSource, JavaInputStream

VALIDATION_CHUNK = 1 << 16
VALIDATION_OUTPUT = 1 << 20


def _libbzip2_accepts(source: BufferedSource) -> bool:
    decompressor = bz2.BZ2Decompressor()
    try:
        while not decompressor.eof:
            chunk = b""
            if decompressor.needs_input:
                chunk = source.jread(VALIDATION_CHUNK)
                if not chunk:
                    return False
            decompressor.decompress(chunk, max_length=VALIDATION_OUTPUT)
    except (OSError, EOFError, ValueError):
        return False
    finally:
        source.close()
    return True


class Libbzip2Source(JavaInputStream):
    def __init__(self, source: BufferedSource) -> None:
        self._source = source
        self._decompressor = bz2.BZ2Decompressor()
        self._buffer = b""

    def jread(self, size: int) -> bytes:
        while len(self._buffer) < size and not self._decompressor.eof:
            chunk = b""
            if self._decompressor.needs_input:
                chunk = self._source.jread(VALIDATION_CHUNK)
                if not chunk:
                    break
            self._buffer += self._decompressor.decompress(
                chunk, max_length=size - len(self._buffer)
            )
        out, self._buffer = self._buffer[:size], self._buffer[size:]
        return out

    def close(self) -> None:
        self._source.close()


class CommonsBzip2Source(JavaInputStream):
    def __init__(self, source: BufferedSource) -> None:
        self._source = source
        self._decoder = CommonsBzip2(source)

    def jread(self, size: int) -> bytes:
        return self._decoder.read(size)

    def close(self) -> None:
        self._source.close()


def open_bzip2(reopen: Callable[[], BufferedSource]) -> JavaInputStream:
    if _libbzip2_accepts(reopen()):
        return Libbzip2Source(reopen())
    source = reopen()
    try:
        return CommonsBzip2Source(source)
    except BaseException:
        source.close()
        raise
