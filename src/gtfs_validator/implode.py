from __future__ import annotations

from gtfs_validator.bitinput import BitInput
from gtfs_validator.javaio import (
    EOF_EXCEPTION,
    BufferedSource,
    JavaInputStream,
    JavaStreamError,
    io_error,
)

UNDEFINED = -1
NODE = -2
BAD_STREAM = "bad IMPLODE stream"
WINDOW_BYTES = 32 * 1024
_INT_MASK = 0xFFFFFFFF


class _BadTree(Exception):
    pass


def _reverse32(value: int) -> int:
    return int(f"{value & _INT_MASK:032b}"[::-1], 2)


class BinaryTree:
    def __init__(self, depth: int) -> None:
        self.tree = [UNDEFINED] * ((1 << (depth + 1)) - 1)

    def add_leaf(self, path: int, depth: int, value: int) -> None:
        node = 0
        while depth > 0:
            self.tree[node] = NODE
            node = 2 * node + 1 + (path & 1)
            path >>= 1
            depth -= 1
        if self.tree[node] != UNDEFINED:
            raise _BadTree(
                f"Tree value at index {node} has already been assigned ({self.tree[node]})"
            )
        self.tree[node] = value

    def read(self, bits: BitInput) -> int:
        current = 0
        while True:
            bit = bits.read_bits(1)
            if bit == -1:
                return -1
            child = 2 * current + 1 + bit
            value = self.tree[child]
            if value == NODE:
                current = child
            elif value != UNDEFINED:
                return value
            else:
                raise io_error(f"The child {bit} of node at index {current} is not defined")


def decode_tree(source: BufferedSource, total: int) -> BinaryTree:
    size = source.read_byte() + 1
    if size == 0:
        raise io_error("Cannot read the size of the encoded tree, unexpected end of stream")
    encoded = bytearray()
    while len(encoded) < size:
        value = source.read_byte()
        if value < 0:
            break
        encoded.append(value)
    if len(encoded) != size:
        raise io_error(None, EOF_EXCEPTION)
    lengths = [0] * total
    position = 0
    longest = 0
    for byte in encoded:
        count = ((byte & 0xF0) >> 4) + 1
        if position + count > total:
            raise io_error("Number of values exceeds given total number of values")
        bit_length = (byte & 0x0F) + 1
        lengths[position : position + count] = [bit_length] * count
        position += count
        longest = max(longest, bit_length)
    order = sorted(range(total), key=lambda value: (lengths[value], value))
    codes = [0] * total
    code = 0
    increment = 0
    last = 0
    for index in range(total - 1, -1, -1):
        code += increment
        length = lengths[order[index]]
        if length != last:
            last = length
            increment = 1 << (16 - last)
        codes[order[index]] = code
    tree = BinaryTree(longest)
    for value, bit_length in enumerate(lengths):
        if bit_length > 0:
            tree.add_leaf(_reverse32(codes[value] << 16), bit_length, value)
    return tree


class ExplodeSource(JavaInputStream):
    def __init__(self, dictionary_size: int, trees: int, source: BufferedSource) -> None:
        self._source = source
        self._dictionary_size = dictionary_size
        self._trees = trees
        self._bits: BitInput | None = None
        self._literals: BinaryTree | None = None
        self._lengths: BinaryTree | None = None
        self._distances: BinaryTree | None = None
        self._window = bytearray(WINDOW_BYTES)
        self._read_at = 0
        self._write_at = 0

    def _init(self) -> BitInput:
        if self._bits is None:
            if self._trees == 3:
                self._literals = decode_tree(self._source, 256)
            self._lengths = decode_tree(self._source, 64)
            self._distances = decode_tree(self._source, 64)
            self._bits = BitInput(self._source, little_endian=True)
        return self._bits

    def _put(self, value: int) -> None:
        self._window[self._write_at] = value & 0xFF
        self._write_at = (self._write_at + 1) % WINDOW_BYTES

    def _copy(self, distance: int, length: int) -> None:
        start = self._write_at - distance
        for position in range(start, start + length):
            self._put(self._window[(position + WINDOW_BYTES) % WINDOW_BYTES])

    def _fill(self) -> None:
        bits = self._init()
        bit = bits.read_bits(1)
        if bit == -1:
            return
        if bit == 1:
            literal = self._literals.read(bits) if self._literals is not None else bits.read_bits(8)
            if literal != -1:
                self._put(literal)
            return
        low_size = 6 if self._dictionary_size == 4096 else 7
        low = bits.read_bits(low_size)
        high = self._distances.read(bits)
        if high == -1 and low <= 0:
            return
        distance = (high << low_size) | low
        length = self._lengths.read(bits)
        if length == 63:
            extra = bits.read_bits(8)
            if extra == -1:
                return
            length += extra
        self._copy(distance + 1, length + self._trees)

    def _next(self) -> int:
        if self._read_at == self._write_at:
            try:
                self._fill()
            except _BadTree:
                raise io_error(BAD_STREAM) from None
        if self._read_at == self._write_at:
            return -1
        value = self._window[self._read_at]
        self._read_at = (self._read_at + 1) % WINDOW_BYTES
        return value

    def read_byte(self) -> int:
        return self._next()

    def jread(self, size: int) -> bytes:
        first = self._next()
        if first < 0:
            return b""
        out = bytearray((first,))
        while len(out) < size:
            if self._read_at != self._write_at:
                end = self._write_at if self._write_at > self._read_at else WINDOW_BYTES
                end = min(end, self._read_at + size - len(out))
                out += self._window[self._read_at : end]
                self._read_at = end % WINDOW_BYTES
                continue
            try:
                value = self._next()
            except JavaStreamError as failure:
                if failure.is_io:
                    break
                raise
            if value < 0:
                break
            out.append(value)
        return bytes(out)

    def close(self) -> None:
        self._source.close()
