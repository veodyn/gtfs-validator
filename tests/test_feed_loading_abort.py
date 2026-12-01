from __future__ import annotations

import struct
import zipfile

import pytest

from gtfs_validator.cli import main
from test_summary_features import CLEAN_FEED

LOCAL_HEADER = b"PK\x03\x04"
CENTRAL_HEADER = b"PK\x01\x02"
AES_ENCRYPTED_METHOD = 99
ENCRYPTED_FLAG = 0x1


def _patch_member(raw: bytearray, member: bytes, *, method: int | None, flag: int | None) -> None:
    layouts = (
        (LOCAL_HEADER, 26, 30, 8, 6),
        (CENTRAL_HEADER, 28, 46, 10, 8),
    )
    for signature, name_length_at, name_at, method_at, flag_at in layouts:
        offset = raw.find(signature)
        while offset >= 0:
            length = struct.unpack_from("<H", raw, offset + name_length_at)[0]
            if bytes(raw[offset + name_at : offset + name_at + length]) == member:
                if method is not None:
                    struct.pack_into("<H", raw, offset + method_at, method)
                if flag is not None:
                    struct.pack_into("<H", raw, offset + flag_at, flag)
            offset = raw.find(signature, offset + 4)


def _feed(tmp_path, member: str, *, method: int | None = None, flag: int | None = None):
    feed = tmp_path / "feed.zip"
    with zipfile.ZipFile(feed, "w") as archive:
        for name, text in CLEAN_FEED.items():
            archive.writestr(name, text)
    raw = bytearray(feed.read_bytes())
    _patch_member(raw, member.encode(), method=method, flag=flag)
    feed.write_bytes(bytes(raw))
    return feed


LZMA_METHOD = 14
UNOPENABLE = [
    pytest.param({"method": AES_ENCRYPTED_METHOD}, id="unsupported-method"),
    pytest.param({"method": LZMA_METHOD}, id="lzma-which-commons-compress-cannot-open"),
    pytest.param({"flag": ENCRYPTED_FLAG}, id="encrypted"),
]


def _lzma_feed(tmp_path):
    feed = tmp_path / "feed.zip"
    with zipfile.ZipFile(feed, "w") as archive:
        for name, text in CLEAN_FEED.items():
            method = zipfile.ZIP_LZMA if name == "stops.txt" else zipfile.ZIP_DEFLATED
            archive.writestr(name, text, compress_type=method)
    return feed


def test_a_real_lzma_member_stops_the_run_although_python_could_read_it(tmp_path):
    out = tmp_path / "out"
    assert main(["-i", str(_lzma_feed(tmp_path)), "-o", str(out)]) == 255
    assert not out.exists()


def _corrupt_local_header(tmp_path, offset_in_header: int, replacement: bytes):
    feed = tmp_path / "feed.zip"
    with zipfile.ZipFile(feed, "w") as archive:
        for name, text in CLEAN_FEED.items():
            archive.writestr(name, text)
    raw = bytearray(feed.read_bytes())
    with zipfile.ZipFile(feed) as archive:
        start = archive.getinfo("stops.txt").header_offset + offset_in_header
    raw[start : start + len(replacement)] = replacement
    feed.write_bytes(bytes(raw))
    return feed


@pytest.mark.parametrize(
    ("offset_in_header", "replacement"),
    [pytest.param(0, b"PK\x07\x07", id="bad-magic"), pytest.param(30, b"stopz", id="bad-name")],
)
def test_a_damaged_local_header_still_writes_reports(tmp_path, offset_in_header, replacement):
    feed = _corrupt_local_header(tmp_path, offset_in_header, replacement)
    out = tmp_path / "out"
    assert main(["-i", str(feed), "-o", str(out)]) == 0
    assert (out / "report.json").exists()


@pytest.mark.parametrize("damage", UNOPENABLE)
@pytest.mark.parametrize("threads", [1, 2])
def test_a_member_that_cannot_be_opened_stops_the_run_with_no_reports(tmp_path, damage, threads):
    feed = _feed(tmp_path, "stops.txt", **damage)
    out = tmp_path / "out"
    assert main(["-i", str(feed), "-o", str(out), "-t", str(threads)]) == 255
    assert not out.exists()


def test_stdout_mode_prints_nothing_when_the_run_stops(tmp_path, capsys):
    feed = _feed(tmp_path, "stops.txt", method=AES_ENCRYPTED_METHOD)
    assert main(["-i", str(feed), "--stdout"]) == 255
    assert capsys.readouterr().out == ""
