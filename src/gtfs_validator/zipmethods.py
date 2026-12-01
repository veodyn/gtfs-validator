from __future__ import annotations

import zipfile

ZIP_ENCRYPTED_FLAG = 0x1
ZIP_UNSHRUNK = 1
ZIP_IMPLODED = 6
ZIP_DEFLATE64 = 9
COMMONS_COMPRESS_OPENABLE_METHODS = frozenset(
    {
        zipfile.ZIP_STORED,
        ZIP_UNSHRUNK,
        ZIP_IMPLODED,
        zipfile.ZIP_DEFLATED,
        ZIP_DEFLATE64,
        zipfile.ZIP_BZIP2,
    }
)


def commons_compress_can_open(info: zipfile.ZipInfo) -> bool:
    if info.flag_bits & ZIP_ENCRYPTED_FLAG:
        return False
    return info.compress_type in COMMONS_COMPRESS_OPENABLE_METHODS
