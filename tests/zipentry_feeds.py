from __future__ import annotations

import bz2
import struct
import zipfile
import zlib
from pathlib import Path

from test_summary_features import CLEAN_FEED
from zipmethod_encoders import ENCODERS, relabel

STOP_TIMES_HEADER = b"trip_id,arrival_time,departure_time,stop_id,stop_sequence"
INVALID_BLOCK_TYPE = b"\x07" + bytes(range(64))


def single_trip_stop_times(rows: int, separator: bytes = b"\n", blank_lines: int = 0) -> bytes:
    body = [STOP_TIMES_HEADER + separator + b"\n" * blank_lines]
    body += [b"T1,08:00:00,08:00:00,S1,%d%s" % (row + 1, separator) for row in range(rows)]
    return b"".join(body)


def deflate_failing_after(body: bytes, good_bytes: int) -> bytes:
    compressor = zlib.compressobj(6, zlib.DEFLATED, -zlib.MAX_WBITS)
    head = compressor.compress(body[:good_bytes]) + compressor.flush(zlib.Z_FULL_FLUSH)
    return head + INVALID_BLOCK_TYPE


def _members() -> dict[str, bytes]:
    return {name: text.encode() for name, text in CLEAN_FEED.items()}


def _patch_sizes(target: Path, name: str, method: int, crc: int, size: int) -> None:
    raw = bytearray(target.read_bytes())
    for signature, name_at, length_at, method_at, crc_at, size_at in (
        (b"PK\x03\x04", 30, 26, 8, 14, 22),
        (b"PK\x01\x02", 46, 28, 10, 16, 24),
    ):
        offset = raw.find(signature)
        while offset >= 0:
            length = struct.unpack_from("<H", raw, offset + length_at)[0]
            if bytes(raw[offset + name_at : offset + name_at + length]) == name.encode():
                struct.pack_into("<H", raw, offset + method_at, method)
                struct.pack_into("<I", raw, offset + crc_at, crc)
                struct.pack_into("<I", raw, offset + size_at, size)
            offset = raw.find(signature, offset + 4)
    target.write_bytes(bytes(raw))


def feed_with_payload(
    target: Path, name: str, body: bytes, payload: bytes, method: int = zipfile.ZIP_DEFLATED
) -> Path:
    members = _members()
    members[name] = payload
    with zipfile.ZipFile(target, "w") as archive:
        for member, data in members.items():
            archive.writestr(member, data, compress_type=zipfile.ZIP_STORED)
    _patch_sizes(target, name, method, zlib.crc32(body), len(body))
    return target


def feed_with_methods(target: Path, methods: dict[str, int], overrides=None) -> Path:
    members = _members()
    members.update(overrides or {})
    with zipfile.ZipFile(target, "w") as archive:
        for member, data in members.items():
            method = methods.get(member, zipfile.ZIP_DEFLATED)
            if method in ENCODERS:
                archive.writestr(member, ENCODERS[method](data), compress_type=zipfile.ZIP_STORED)
            elif method == zipfile.ZIP_BZIP2:
                archive.writestr(member, bz2.compress(data, 1), compress_type=zipfile.ZIP_STORED)
            else:
                archive.writestr(member, data, compress_type=method)
    relabel(target, {member: method for member, method in methods.items() if method != 0})
    return target
