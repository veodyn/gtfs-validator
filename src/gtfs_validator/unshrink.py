from __future__ import annotations

from gtfs_validator.bitinput import BitInput
from gtfs_validator.javaio import BufferedSource, JavaInputStream, index_error, io_error

MAX_CODE_SIZE = 13
MAX_TABLE_SIZE = 1 << MAX_CODE_SIZE
DEFAULT_CODE_SIZE = 9
CLEAR_CODE = 1 << (DEFAULT_CODE_SIZE - 1)
UNUSED_PREFIX = -1


class UnshrinkSource(JavaInputStream):
    def __init__(self, source: BufferedSource) -> None:
        self._source = source
        self._bits = BitInput(source, little_endian=True)
        self._code_size = DEFAULT_CODE_SIZE
        self._previous_code = UNUSED_PREFIX
        self._previous_first = 0
        self._prefixes = [UNUSED_PREFIX] * 256 + [0] * (MAX_TABLE_SIZE - 256)
        self._characters = bytearray(range(256)) + bytearray(MAX_TABLE_SIZE - 256)
        self._used = [True] * 256 + [False] * (MAX_TABLE_SIZE - 256)
        self._table_size = CLEAR_CODE + 1
        self._stack = b""

    def _add_entry(self, previous: int, character: int) -> int:
        size = self._table_size
        while size < MAX_TABLE_SIZE and self._used[size]:
            size += 1
        self._table_size = size
        if size >= MAX_TABLE_SIZE:
            return -1
        self._prefixes[size] = previous
        self._characters[size] = character
        self._table_size = size + 1
        self._used[size] = True
        return size

    def _expand(self, code: int, added_unfinished: bool) -> None:
        chain = bytearray()
        entry = code
        while entry >= 0:
            if len(chain) >= MAX_TABLE_SIZE:
                raise index_error(-1, MAX_TABLE_SIZE)
            chain.append(self._characters[entry])
            entry = self._prefixes[entry]
        if not chain:
            raise index_error(MAX_TABLE_SIZE, MAX_TABLE_SIZE)
        chain.reverse()
        if self._previous_code != UNUSED_PREFIX and not added_unfinished:
            self._add_entry(self._previous_code, chain[0])
        self._previous_code = code
        self._previous_first = chain[0]
        self._stack = bytes(chain)

    def _next_symbol(self) -> int:
        code = self._bits.read_bits(self._code_size)
        if code < 0:
            return -1
        if code != CLEAR_CODE:
            added_unfinished = False
            effective = code
            if not self._used[code]:
                if self._previous_code == UNUSED_PREFIX:
                    raise io_error("The first code can't be a reference to its preceding code")
                effective = self._add_entry(self._previous_code, self._previous_first)
                added_unfinished = True
            self._expand(effective, added_unfinished)
            return 0
        sub_code = self._bits.read_bits(self._code_size)
        if sub_code < 0:
            raise io_error("Unexpected EOF;")
        if sub_code == 1:
            if self._code_size >= MAX_CODE_SIZE:
                raise io_error("Attempt to increase code size beyond maximum")
            self._code_size += 1
        elif sub_code == 2:
            self._partial_clear()
            self._table_size = CLEAR_CODE + 1
        else:
            raise io_error(f"Invalid clear code subcode {sub_code}")
        return 0

    def _partial_clear(self) -> None:
        parents = [False] * MAX_TABLE_SIZE
        for index in range(MAX_TABLE_SIZE):
            if self._used[index] and self._prefixes[index] != UNUSED_PREFIX:
                parents[self._prefixes[index]] = True
        for index in range(CLEAR_CODE + 1, MAX_TABLE_SIZE):
            if not parents[index]:
                self._used[index] = False
                self._prefixes[index] = UNUSED_PREFIX

    def jread(self, size: int) -> bytes:
        out = bytearray(self._stack[:size])
        self._stack = self._stack[len(out) :]
        while len(out) < size:
            if self._next_symbol() < 0:
                return bytes(out)
            taken = self._stack[: size - len(out)]
            self._stack = self._stack[len(taken) :]
            out += taken
        return bytes(out)

    def close(self) -> None:
        self._source.close()
