from __future__ import annotations

import re
import struct

LONE_SURROGATE = re.compile("[\ud800-\udfff]")
BUFFER_CHARS = 8192
HIGH_SURROGATES = range(0xD800, 0xDC00)
LOW_SURROGATES = range(0xDC00, 0xE000)


def _units(text: str) -> tuple[int, ...]:
    raw = text.encode("utf-16-le", "surrogatepass")
    return struct.unpack(f"<{len(raw) // 2}H", raw)


def _utf8(units: tuple[int, ...]) -> bytes:
    return struct.pack(f"<{len(units)}H", *units).decode("utf-16-le").encode("utf-8")


def _first_lone_unit(units: tuple[int, ...]) -> int | None:
    index = 0
    while index < len(units):
        unit = units[index]
        if (
            unit in HIGH_SURROGATES
            and index + 1 < len(units)
            and units[index + 1] in LOW_SURROGATES
        ):
            index += 2
            continue
        if unit in HIGH_SURROGATES or unit in LOW_SURROGATES:
            return index
        index += 1
    return None


def buffered_utf8(text: str) -> bytes:
    if not LONE_SURROGATE.search(text):
        return text.encode("utf-8")
    units = _units(text)
    lone = _first_lone_unit(units)
    if lone is None:
        return _utf8(units)
    written = _utf8(units[:lone])
    chunk_start = lone - lone % BUFFER_CHARS
    chunk_was_flushed_when_full = len(units) > chunk_start + BUFFER_CHARS
    if not chunk_was_flushed_when_full:
        return written
    starts_inside_a_pair = chunk_start > 0 and units[chunk_start] in LOW_SURROGATES
    if starts_inside_a_pair:
        return written
    return written + _utf8(units[chunk_start:lone])
