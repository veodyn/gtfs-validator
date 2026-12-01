from __future__ import annotations

from typing import BinaryIO

IO_EXCEPTION = "java.io.IOException"
EOF_EXCEPTION = "java.io.EOFException"
ZIP_EXCEPTION = "java.util.zip.ZipException"
ILLEGAL_STATE = "java.lang.IllegalStateException"
ILLEGAL_ARGUMENT = "java.lang.IllegalArgumentException"
INDEX_OUT_OF_BOUNDS = "java.lang.ArrayIndexOutOfBoundsException"
BUFFER_SIZE = 8192


class JavaStreamError(Exception):
    def __init__(self, java_class: str, message: str | None, is_io: bool = True) -> None:
        super().__init__(message)
        self.java_class = java_class
        self.java_message = message
        self.is_io = is_io


def io_error(message: str | None, java_class: str = IO_EXCEPTION) -> JavaStreamError:
    return JavaStreamError(java_class, message)


def runtime_error(java_class: str, message: str | None) -> JavaStreamError:
    return JavaStreamError(java_class, message, is_io=False)


def index_error(index: int, length: int) -> JavaStreamError:
    return runtime_error(INDEX_OUT_OF_BOUNDS, f"Index {index} out of bounds for length {length}")


def checked_index(index: int, length: int) -> int:
    if index < 0 or index >= length:
        raise index_error(index, length)
    return index


class JavaInputStream:
    def read_byte(self) -> int:
        data = self.jread(1)
        return data[0] if data else -1

    def jread(self, size: int) -> bytes:
        raise NotImplementedError

    def available(self) -> int:
        return 0

    def close(self) -> None:
        return None

    def read(self, size: int = -1) -> bytes:
        chunks = []
        remaining = size
        while remaining != 0:
            chunk = self.jread(BUFFER_SIZE if remaining < 0 else min(remaining, BUFFER_SIZE))
            if not chunk:
                break
            chunks.append(chunk)
            if remaining > 0:
                remaining -= len(chunk)
        return b"".join(chunks)

    def __enter__(self) -> JavaInputStream:
        return self

    def __exit__(self, *_: object) -> None:
        self.close()


class BoundedSource(JavaInputStream):
    def __init__(self, handle: BinaryIO, start: int, remaining: int) -> None:
        self._handle = handle
        self._position = start
        self._remaining = remaining

    def jread(self, size: int) -> bytes:
        if self._remaining <= 0:
            return b""
        self._handle.seek(self._position)
        data = self._handle.read(min(size, self._remaining))
        if not data:
            self._remaining = 0
            return b""
        self._position += len(data)
        self._remaining -= len(data)
        return data

    def close(self) -> None:
        self._handle.close()


class BufferedSource(JavaInputStream):
    def __init__(self, source: JavaInputStream) -> None:
        self._source = source
        self._buffer = b""
        self._position = 0

    def _fill(self) -> None:
        self._buffer = self._source.jread(BUFFER_SIZE)
        self._position = 0

    def read_byte(self) -> int:
        if self._position >= len(self._buffer):
            self._fill()
            if self._position >= len(self._buffer):
                return -1
        value = self._buffer[self._position]
        self._position += 1
        return value

    def _read1(self, size: int) -> bytes:
        if self._position >= len(self._buffer):
            if size >= BUFFER_SIZE:
                return self._source.jread(size)
            self._fill()
            if self._position >= len(self._buffer):
                return b""
        end = min(len(self._buffer), self._position + size)
        chunk = self._buffer[self._position : end]
        self._position = end
        return chunk

    def jread(self, size: int) -> bytes:
        chunks = []
        total = 0
        while True:
            chunk = self._read1(size - total)
            if not chunk:
                return b"".join(chunks)
            chunks.append(chunk)
            total += len(chunk)
            if total >= size or self._source.available() <= 0:
                return b"".join(chunks)

    def available(self) -> int:
        return len(self._buffer) - self._position + self._source.available()

    def close(self) -> None:
        self._source.close()


class FileSource(JavaInputStream):
    def __init__(self, handle: BinaryIO, size: int) -> None:
        self._handle = handle
        self._remaining = size

    def jread(self, size: int) -> bytes:
        data = self._handle.read(size)
        self._remaining -= len(data)
        return data

    def available(self) -> int:
        return max(0, self._remaining)

    def close(self) -> None:
        self._handle.close()
