from __future__ import annotations

import pytest

from gtfs_validator.bitinput import BitInput
from gtfs_validator.javaio import JavaInputStream, JavaStreamError

NINE_BYTES = bytes((0xB5, 0x01, 0x7E, 0xC3, 0x99, 0x00, 0xFF, 0x42, 0x1D))


class _Bytes(JavaInputStream):
    def __init__(self, data: bytes) -> None:
        self._data = data
        self._at = 0

    def jread(self, size: int) -> bytes:
        chunk = self._data[self._at : self._at + size]
        self._at += len(chunk)
        return chunk

    def available(self) -> int:
        return len(self._data) - self._at


def test_little_endian_bits_come_from_the_low_end_of_each_byte():
    bits = BitInput(_Bytes(b"\xb5\x01"), little_endian=True)
    assert (bits.read_bits(3), bits.read_bits(6)) == (0b101, 0b110110)


def test_big_endian_bits_come_from_the_high_end_of_each_byte():
    bits = BitInput(_Bytes(b"\xb5\x01"), little_endian=False)
    assert (bits.read_bits(3), bits.read_bits(6)) == (0b101, 0b101010)


def test_a_read_past_the_end_returns_minus_one_and_keeps_what_was_cached():
    bits = BitInput(_Bytes(b"\xff"), little_endian=True)
    assert bits.read_bits(9) == -1
    assert bits.read_bits(8) == 0xFF


@pytest.mark.parametrize("little_endian", [True, False])
def test_a_read_wider_than_the_cache_takes_part_of_one_more_byte(little_endian):
    bits = BitInput(_Bytes(NINE_BYTES), little_endian=little_endian)
    bits.read_bits(7)
    mask = (1 << 62) - 1
    if little_endian:
        expected = (int.from_bytes(NINE_BYTES, "little") >> 7) & mask
    else:
        expected = (int.from_bytes(NINE_BYTES, "big") >> 3) & mask
    assert bits.read_bits(62) == expected


def test_alignment_drops_the_bits_left_in_the_current_byte():
    bits = BitInput(_Bytes(b"\xff\x0f"), little_endian=True)
    bits.read_bits(3)
    bits.align_with_byte_boundary()
    assert bits.bits_cached() == 0
    assert bits.bits_available() == 8
    assert bits.read_bits(8) == 0x0F


def test_more_than_sixty_three_bits_is_refused_as_commons_compress_does():
    with pytest.raises(JavaStreamError) as raised:
        BitInput(_Bytes(b""), little_endian=True).read_bits(64)
    assert raised.value.java_message == "count must not be negative or greater than 63"
