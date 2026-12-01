from __future__ import annotations

import struct
import zipfile
import zlib
from pathlib import Path

LOCAL = b"PK\x03\x04"
CENTRAL = b"PK\x01\x02"
UNSHRUNK = 1
IMPLODED = 6
DEFLATE64 = 9
FIXED_SIX_BIT_TREE = bytes((3, 0xF5, 0xF5, 0xF5, 0xF5))


class _LittleEndianBits:
    def __init__(self) -> None:
        self._out = bytearray()
        self._value = 0
        self._size = 0

    def write(self, value: int, count: int) -> None:
        self._value |= value << self._size
        self._size += count
        while self._size >= 8:
            self._out.append(self._value & 0xFF)
            self._value >>= 8
            self._size -= 8

    def finish(self) -> bytes:
        if self._size:
            self._out.append(self._value & 0xFF)
        return bytes(self._out)


def shrink_literals(data: bytes) -> bytes:
    bits = _LittleEndianBits()
    for byte in data:
        bits.write(byte, 9)
    return bits.finish()


def implode_literals(data: bytes) -> bytes:
    bits = _LittleEndianBits()
    for byte in data:
        bits.write(1, 1)
        bits.write(byte, 8)
    return FIXED_SIX_BIT_TREE + FIXED_SIX_BIT_TREE + bits.finish()


def deflate64_compatible(data: bytes) -> bytes:
    compressor = zlib.compressobj(6, zlib.DEFLATED, -zlib.MAX_WBITS)
    return compressor.compress(data) + compressor.flush()


ENCODERS = {UNSHRUNK: shrink_literals, IMPLODED: implode_literals, DEFLATE64: deflate64_compatible}


def relabel(target: Path, methods: dict[str, int]) -> None:
    raw = bytearray(target.read_bytes())
    for signature, name_at, method_at, length_at in ((LOCAL, 30, 8, 26), (CENTRAL, 46, 10, 28)):
        offset = raw.find(signature)
        while offset >= 0:
            length = struct.unpack_from("<H", raw, offset + length_at)[0]
            name = bytes(raw[offset + name_at : offset + name_at + length]).decode()
            if name in methods:
                struct.pack_into("<H", raw, offset + method_at, methods[name])
            offset = raw.find(signature, offset + 4)
    target.write_bytes(bytes(raw))


def write_feed(target: Path, members: dict[str, bytes], methods: dict[str, int]) -> Path:
    with zipfile.ZipFile(target, "w") as archive:
        for name, body in members.items():
            method = methods.get(name)
            if method in ENCODERS:
                archive.writestr(name, ENCODERS[method](body), compress_type=zipfile.ZIP_STORED)
            else:
                archive.writestr(name, body, compress_type=method or zipfile.ZIP_DEFLATED)
    relabel(target, {name: method for name, method in methods.items() if method in ENCODERS})
    return target
