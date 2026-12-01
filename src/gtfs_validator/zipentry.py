from __future__ import annotations

import struct
import zipfile
from pathlib import Path

from gtfs_validator.error_ids import AppError, ErrorIds
from gtfs_validator.inflate import InflaterSource
from gtfs_validator.javaio import BoundedSource, BufferedSource, JavaInputStream, JavaStreamError
from gtfs_validator.zipmethods import (
    ZIP_DEFLATE64,
    ZIP_UNSHRUNK,
    commons_compress_can_open,
)

LOCAL_HEADER_LENGTHS_AT = 26
LOCAL_HEADER_FIXED_BYTES = 30
EIGHT_K_DICTIONARY_FLAG = 0x2
THREE_TREES_FLAG = 0x4


class _Entry:
    def __init__(self, archive: Path, info: zipfile.ZipInfo) -> None:
        self.info = info
        self._archive = archive
        with archive.open("rb") as handle:
            handle.seek(info.header_offset + LOCAL_HEADER_LENGTHS_AT)
            name_length, extra_length = struct.unpack("<HH", handle.read(4))
        self._start = info.header_offset + LOCAL_HEADER_FIXED_BYTES + name_length + extra_length

    def raw(self) -> BufferedSource:
        handle = self._archive.open("rb")
        return BufferedSource(BoundedSource(handle, self._start, self.info.compress_size))


def _decoded(entry: _Entry) -> JavaInputStream:
    info = entry.info
    method = info.compress_type
    if method == zipfile.ZIP_BZIP2:
        from gtfs_validator.bzip2 import open_bzip2

        return open_bzip2(entry.raw)
    raw = entry.raw()
    try:
        if method == zipfile.ZIP_STORED:
            return raw
        if method == zipfile.ZIP_DEFLATED:
            return InflaterSource(raw)
        if method == ZIP_DEFLATE64:
            from gtfs_validator.deflate64 import Deflate64Source

            return Deflate64Source(raw)
        if method == ZIP_UNSHRUNK:
            from gtfs_validator.unshrink import UnshrinkSource

            return UnshrinkSource(raw)
        from gtfs_validator.implode import ExplodeSource

        dictionary = 8192 if info.flag_bits & EIGHT_K_DICTIONARY_FLAG else 4096
        trees = 3 if info.flag_bits & THREE_TREES_FLAG else 2
        return ExplodeSource(dictionary, trees, raw)
    except BaseException:
        raw.close()
        raise


def open_zip_entry(archive: Path, info: zipfile.ZipInfo, filename: str) -> JavaInputStream:
    if not commons_compress_can_open(info):
        raise AppError(
            ErrorIds.FEED_MEMBER_UNOPENABLE,
            f"Unsupported compression method {info.compress_type} or encryption",
            {"filename": filename},
        )
    try:
        return _decoded(_Entry(archive, info))
    except JavaStreamError as failure:
        raise AppError(
            ErrorIds.FEED_MEMBER_UNOPENABLE,
            f"{failure.java_class}: {failure.java_message}",
            {"filename": filename},
        ) from None
