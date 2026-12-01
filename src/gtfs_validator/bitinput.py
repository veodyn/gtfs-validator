from __future__ import annotations

from gtfs_validator.javaio import JavaInputStream, io_error

MAXIMUM_CACHE_SIZE = 63
_ENSURE_LIMIT = 57
_SIXTY_FOUR_BITS = (1 << 64) - 1


class BitInput:
    def __init__(self, source: JavaInputStream, little_endian: bool) -> None:
        self._source = source
        self._little_endian = little_endian
        self._cache = 0
        self._size = 0
        self.bytes_read = 0

    def _ensure(self, count: int) -> bool:
        while self._size < count and self._size < _ENSURE_LIMIT:
            value = self._source.read_byte()
            if value < 0:
                return True
            self.bytes_read += 1
            if self._little_endian:
                self._cache |= value << self._size
            else:
                self._cache = ((self._cache << 8) | value) & _SIXTY_FOUR_BITS
            self._size += 8
        return False

    def read_bits(self, count: int) -> int:
        if count < 0 or count > MAXIMUM_CACHE_SIZE:
            raise io_error(f"count must not be negative or greater than {MAXIMUM_CACHE_SIZE}")
        if self._ensure(count):
            return -1
        if self._size < count:
            return self._read_beyond_cache(count)
        return self._take(count)

    def _take(self, count: int) -> int:
        mask = (1 << count) - 1
        if self._little_endian:
            bits = self._cache & mask
            self._cache >>= count
        else:
            bits = (self._cache >> (self._size - count)) & mask
        self._size -= count
        return bits

    def _read_beyond_cache(self, count: int) -> int:
        missing = count - self._size
        overflow_bits = 8 - missing
        value = self._source.read_byte()
        if value < 0:
            return value
        self.bytes_read += 1
        if self._little_endian:
            self._cache |= (value & ((1 << missing) - 1)) << self._size
            overflow = (value >> missing) & ((1 << overflow_bits) - 1)
        else:
            self._cache = ((self._cache << missing) & _SIXTY_FOUR_BITS) | (
                (value >> overflow_bits) & ((1 << missing) - 1)
            )
            overflow = value & ((1 << overflow_bits) - 1)
        bits = self._cache & ((1 << count) - 1)
        self._cache = overflow
        self._size = overflow_bits
        return bits

    def bits_cached(self) -> int:
        return self._size

    def bits_available(self) -> int:
        return self._size + 8 * self._source.available()

    def align_with_byte_boundary(self) -> None:
        skip = self._size % 8
        if skip:
            self._take(skip)

    def clear_bit_cache(self) -> None:
        self._cache = 0
        self._size = 0
