from __future__ import annotations

import bz2
import hashlib
import struct
import zipfile
import zlib
from pathlib import Path

import pytest

from gtfs_validator.error_ids import AppError, ErrorIds
from gtfs_validator.javaio import JavaStreamError
from gtfs_validator.zipentry import open_zip_entry
from zipmethod_encoders import implode_literals, shrink_literals

FIXTURES = Path(__file__).parent / "fixtures" / "zipmethods"
COMMONS_COMPRESS_DIGESTS = [
    ("deflate64.zip", "input2", 3072, "232ac641bd1b38108e7625d65b69286ccaac1b42c743d079656d613e641217dc"),
    ("unshrink.zip", "TEST1.XML", 76, "1f155fbeed0dc3b21ee30e7a648c98ba1123083b814a58ad852d37447a608f0e"),
    ("unshrink.zip", "TEST2.XML", 81, "2402e6ef55b5f8886f6632078f50a23cbc73ece37aac7951e77c2a4098acdf5f"),
    ("implode-4k-2trees.zip", "HEADER.TXT", 818, "fdb715b10947e98f8bfb104194f9be0cda1b809391a8dc2100d78a25c06c7812"),
    ("implode-8k-3trees.zip", "LICENSE.TXT", 11560, "3ddf9be5c28fe27dad143a5dc76eea25222ad1dd68934a047064e56ed2fa40c5"),
]  # fmt: skip
SAMPLE = b"stop_id,stop_name\n" + b"".join(b"S%d,Stop %d\n" % (n, n % 7) for n in range(400))


def _read_all(stream) -> bytes:
    out = bytearray()
    while chunk := stream.jread(8192):
        out += chunk
    return bytes(out)


def _entry(tmp_path: Path, payload: bytes, method: int, flags: int = 0) -> tuple[Path, object]:
    path = tmp_path / "entry.zip"
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("stops.txt", payload)
    raw = bytearray(path.read_bytes())
    for signature, method_at, flags_at in ((b"PK\x03\x04", 8, 6), (b"PK\x01\x02", 10, 8)):
        offset = raw.find(signature)
        struct.pack_into("<H", raw, offset + method_at, method)
        struct.pack_into("<H", raw, offset + flags_at, flags)
    path.write_bytes(bytes(raw))
    with zipfile.ZipFile(path) as archive:
        return path, archive.getinfo("stops.txt")


def _outcome(tmp_path: Path, payload: bytes, method: int, flags: int = 0):
    path, info = _entry(tmp_path, payload, method, flags)
    stream = open_zip_entry(path, info, "stops.txt")
    out = bytearray()
    try:
        while chunk := stream.jread(8192):
            out += chunk
    except JavaStreamError as failure:
        return len(out), failure.java_class, failure.java_message
    return len(out), None, None


@pytest.mark.parametrize(("archive", "member", "size", "digest"), COMMONS_COMPRESS_DIGESTS)
def test_commons_compress_vectors_decode_to_what_commons_compress_reads(
    archive, member, size, digest
):
    path = FIXTURES / archive
    with zipfile.ZipFile(path) as source:
        info = source.getinfo(member)
    data = _read_all(open_zip_entry(path, info, member))
    assert (len(data), hashlib.sha256(data).hexdigest()) == (size, digest)


@pytest.mark.parametrize(
    ("method", "encode"),
    [
        pytest.param(1, shrink_literals, id="unshrink"),
        pytest.param(6, implode_literals, id="implode"),
        pytest.param(9, lambda data: zlib.compress(data, 6, -zlib.MAX_WBITS), id="deflate64"),
        pytest.param(12, lambda data: bz2.compress(data, 1), id="bzip2"),
    ],
)
def test_each_method_returns_the_bytes_it_was_given(tmp_path, method, encode):
    assert _outcome(tmp_path, encode(SAMPLE), method)[1] is None
    path, info = _entry(tmp_path, encode(SAMPLE), method)
    assert _read_all(open_zip_entry(path, info, "stops.txt")) == SAMPLE


def test_a_truncated_deflate_stream_ends_like_the_jdk_inflater(tmp_path):
    payload = zlib.compress(SAMPLE, 6, -zlib.MAX_WBITS)[:-40]
    assert _outcome(tmp_path, payload, 8)[1:] == (
        "java.io.EOFException",
        "Unexpected end of ZLIB input stream",
    )


def test_a_deflate64_block_of_type_three_is_invalid_input(tmp_path):
    assert _outcome(tmp_path, b"\x07" + bytes(16), 9) == (
        0,
        "java.io.IOException",
        "Invalid Deflate64 input",
    )


def test_a_truncated_deflate64_stream_says_so(tmp_path):
    payload = zlib.compress(SAMPLE, 6, -zlib.MAX_WBITS)[:-40]
    assert _outcome(tmp_path, payload, 9)[1:] == (
        "java.io.EOFException",
        "Truncated Deflate64 Stream",
    )


def test_an_unshrink_stream_cannot_open_with_a_reference_to_its_previous_code(tmp_path):
    bits = 300
    payload = bytes((bits & 0xFF, bits >> 8))
    assert _outcome(tmp_path, payload, 1) == (
        0,
        "java.io.IOException",
        "The first code can't be a reference to its preceding code",
    )


def test_an_implode_stream_with_a_short_tree_is_an_eof_with_no_message(tmp_path):
    assert _outcome(tmp_path, bytes((5, 0xF5)), 6) == (0, "java.io.EOFException", None)


def test_a_truncated_implode_stream_just_stops(tmp_path):
    assert _outcome(tmp_path, implode_literals(SAMPLE)[:-3], 6) == (4705, None, None)


def test_a_bzip2_header_that_is_not_bzip2_stops_the_entry_from_opening(tmp_path):
    path, info = _entry(tmp_path, SAMPLE, 12)
    with pytest.raises(AppError) as raised:
        open_zip_entry(path, info, "stops.txt")
    assert raised.value.id is ErrorIds.FEED_MEMBER_UNOPENABLE
    assert "Stream is not in the BZip2 format" in str(raised.value)


def test_a_bzip2_crc_mismatch_surfaces_only_once_the_block_is_read(tmp_path):
    payload = bytearray(bz2.compress(SAMPLE, 1))
    payload[10:14] = bytes(4)
    assert _outcome(tmp_path, bytes(payload), 12) == (0, "java.io.IOException", "BZip2 CRC error")
