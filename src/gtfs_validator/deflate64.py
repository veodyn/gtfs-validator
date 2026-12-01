from __future__ import annotations

from gtfs_validator.bitinput import BitInput
from gtfs_validator.javaio import (
    EOF_EXCEPTION,
    ILLEGAL_ARGUMENT,
    ILLEGAL_STATE,
    BufferedSource,
    JavaInputStream,
    JavaStreamError,
    index_error,
    io_error,
    runtime_error,
)

INVALID_INPUT = "Invalid Deflate64 input"
TRUNCATED = "Truncated Deflate64 Stream"
RUN_LENGTH_TABLE = (
    96, 128, 160, 192, 224, 256, 288, 320, 353, 417, 481, 545, 610, 738, 866, 994,
    1123, 1379, 1635, 1891, 2148, 2660, 3172, 3684, 4197, 5221, 6245, 7269, 112,
)  # fmt: skip
DISTANCE_TABLE = (
    16, 32, 48, 64, 81, 113, 146, 210, 275, 403, 532, 788, 1045, 1557, 2070, 3094,
    4119, 6167, 8216, 12312, 16409, 24601, 32794, 49178, 65563, 98331, 131100, 196636,
    262173, 393245, 524318, 786462,
)  # fmt: skip
CODE_LENGTHS_ORDER = (16, 17, 18, 0, 8, 7, 9, 6, 10, 5, 11, 4, 12, 3, 13, 2, 14, 1, 15)
FIXED_LITERALS = [8] * 144 + [9] * 112 + [7] * 24 + [8] * 8
FIXED_DISTANCE = [5] * 32
MEMORY_BITS = 16


def _table(values: tuple[int, ...], index: int) -> int:
    if index < 0 or index >= len(values):
        raise index_error(index, len(values))
    return values[index]


class _Node:
    __slots__ = ("left", "literal", "right")

    def __init__(self) -> None:
        self.literal = -1
        self.left: _Node | None = None
        self.right: _Node | None = None

    def child(self, bit: int) -> _Node | None:
        if self.literal != -1:
            return self.right if bit else self.left
        if bit:
            if self.right is None:
                self.right = _Node()
            return self.right
        if self.left is None:
            self.left = _Node()
        return self.left


def _codes(lengths: list[int]) -> list[int]:
    for length in lengths:
        if length < 0 or length > 64:
            raise runtime_error(ILLEGAL_ARGUMENT, f"Invalid code {length} in literal table")
    longest = max(lengths, default=0)
    counts = [0] * (longest + 1)
    for length in lengths:
        counts[length] += 1
    code = 0
    next_code = []
    for count in counts:
        code = (code + count) << 1
        next_code.append(code)
    return next_code


def build_tree(lengths: list[int]) -> _Node:
    next_code = _codes(lengths)
    root = _Node()
    for symbol, length in enumerate(lengths):
        if length:
            node: _Node | None = root
            code = next_code[length - 1]
            for position in range(length - 1, -1, -1):
                node = node.child((code >> position) & 1)
                if node is None:
                    raise runtime_error(ILLEGAL_STATE, "node doesn't exist in Huffman tree")
            node.literal = symbol
            node.left = None
            node.right = None
            next_code[length - 1] += 1
    return root


class _Memory:
    def __init__(self) -> None:
        self.data = bytearray(1 << MEMORY_BITS)
        self.mask = len(self.data) - 1
        self.head = 0
        self.wrapped = False

    def add(self, chunk: bytes) -> None:
        size = len(self.data)
        position = 0
        while position < len(chunk):
            room = min(size - self.head, len(chunk) - position)
            self.data[self.head : self.head + room] = chunk[position : position + room]
            position += room
            if self.head + room == size:
                self.wrapped = True
            self.head = (self.head + room) & self.mask

    def _span(self, start: int, length: int) -> bytes:
        end = start + length
        if end <= len(self.data):
            return bytes(self.data[start:end])
        return bytes(self.data[start:]) + bytes(self.data[: end - len(self.data)])

    def record(self, distance: int, length: int) -> bytes:
        if distance > len(self.data):
            raise runtime_error(ILLEGAL_STATE, f"Illegal distance parameter: {distance}")
        start = (self.head - distance) & self.mask
        if not self.wrapped and start >= self.head:
            raise runtime_error(ILLEGAL_STATE, f"Attempt to read beyond memory: dist={distance}")
        period = distance if 0 < distance < length else length
        pattern = self._span(start, period)
        copied = (pattern * (length // max(period, 1) + 1))[:length]
        self.add(copied)
        return copied


class HuffmanDecoder:
    def __init__(self, source: BufferedSource) -> None:
        self._source = source
        self._bits = BitInput(source, little_endian=True)
        self._memory = _Memory()
        self._final = False
        self._state = "initial"
        self._run = b""
        self._block_length = 0
        self._block_read = 0
        self._lengths: _Node | None = None
        self._distances: _Node | None = None

    def _read_bits(self, count: int) -> int:
        value = self._bits.read_bits(count)
        if value == -1:
            raise io_error(TRUNCATED, EOF_EXCEPTION)
        return value

    def _symbol(self, tree: _Node) -> int:
        node: _Node | None = tree
        while node is not None and node.literal == -1:
            node = node.right if self._read_bits(1) else node.left
        return node.literal if node is not None else -1

    def available(self) -> int:
        if self._state == "codes":
            return len(self._run)
        if self._state == "stored":
            remaining = self._block_length - self._block_read
            return min(remaining, self._bits.bits_available() // 8)
        return 0

    def _has_data(self) -> bool:
        if self._state == "codes":
            return True
        if self._state == "stored":
            return self._block_read < self._block_length
        return False

    def decode(self, size: int) -> bytes | None:
        while not self._final or self._has_data():
            if self._state == "initial" or (
                self._state == "stored" and self._block_read >= self._block_length
            ):
                self._start_block()
                continue
            produced = self._read_codes(size) if self._state == "codes" else self._read_stored(size)
            if produced:
                return produced
        return None

    def _start_block(self) -> None:
        self._final = self._read_bits(1) == 1
        mode = self._read_bits(2)
        if mode == 0:
            self._bits.align_with_byte_boundary()
            length = self._read_bits(16)
            complement = self._read_bits(16)
            if ((length ^ 0xFFFF) & 0xFFFF) != complement:
                raise runtime_error(ILLEGAL_STATE, "Illegal LEN / NLEN values")
            self._state = "stored"
            self._block_length = length
            self._block_read = 0
        elif mode == 1:
            self._codes_state(FIXED_LITERALS, FIXED_DISTANCE)
        elif mode == 2:
            self._codes_state(*self._dynamic_tables())
        else:
            raise runtime_error(ILLEGAL_STATE, f"Unsupported compression: {mode}")

    def _codes_state(self, literals: list[int], distances: list[int]) -> None:
        self._lengths = build_tree(literals)
        self._distances = build_tree(distances)
        self._run = b""
        self._state = "codes"

    def _dynamic_tables(self) -> tuple[list[int], list[int]]:
        literal_count = self._read_bits(5) + 257
        distance_count = self._read_bits(5) + 1
        code_lengths = [0] * 19
        for position in range(self._read_bits(4) + 4):
            code_lengths[CODE_LENGTHS_ORDER[position]] = self._read_bits(3)
        tree = build_tree(code_lengths)
        values: list[int] = []
        value = -1
        repeat = 0
        total = literal_count + distance_count
        while len(values) < total:
            if repeat > 0:
                values.append(value)
                repeat -= 1
                continue
            symbol = self._symbol(tree)
            if symbol < 16:
                value = symbol
                values.append(value)
            elif symbol == 16:
                repeat = self._read_bits(2) + 3
            elif symbol == 17:
                value = 0
                repeat = self._read_bits(3) + 3
            elif symbol == 18:
                value = 0
                repeat = self._read_bits(7) + 11
        return values[:literal_count], values[literal_count:]

    def _read_stored(self, size: int) -> bytes:
        wanted = min(self._block_length - self._block_read, size)
        out = bytearray()
        while len(out) < wanted:
            if self._bits.bits_cached() > 0:
                out.append(self._read_bits(8))
                continue
            chunk = self._source.jread(wanted - len(out))
            if not chunk:
                raise io_error(TRUNCATED, EOF_EXCEPTION)
            out += chunk
        produced = bytes(out)
        self._memory.add(produced)
        self._block_read += len(produced)
        return produced

    def _read_codes(self, size: int) -> bytes:
        out = bytearray(self._run[:size])
        self._run = self._run[len(out) :]
        while len(out) < size:
            symbol = self._symbol(self._lengths)
            if symbol < 256:
                byte = bytes((symbol & 0xFF,))
                self._memory.add(byte)
                out += byte
            elif symbol > 256:
                mask = _table(RUN_LENGTH_TABLE, symbol - 257)
                run = (mask >> 5) + self._read_bits(mask & 0x1F)
                distance_mask = _table(DISTANCE_TABLE, self._symbol(self._distances))
                distance = (distance_mask >> 4) + self._read_bits(distance_mask & 0xF)
                self._run = self._memory.record(distance, run)
                taken = self._run[: size - len(out)]
                self._run = self._run[len(taken) :]
                out += taken
            else:
                self._state = "initial"
                return bytes(out)
        return bytes(out)


class Deflate64Source(JavaInputStream):
    def __init__(self, source: BufferedSource) -> None:
        self._source = source
        self._decoder: HuffmanDecoder | None = HuffmanDecoder(source)

    def jread(self, size: int) -> bytes:
        if self._decoder is None:
            return b""
        try:
            produced = self._decoder.decode(size)
        except JavaStreamError as failure:
            if failure.is_io:
                raise
            raise io_error(INVALID_INPUT) from None
        if produced is None:
            self._decoder = None
            return b""
        return produced

    def available(self) -> int:
        return self._decoder.available() if self._decoder is not None else 0

    def close(self) -> None:
        self._source.close()
