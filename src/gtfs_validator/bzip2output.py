from __future__ import annotations

from gtfs_validator.bzip2tables import RNUMS, Tables, check_bounds
from gtfs_validator.javaio import JavaStreamError, checked_index, io_error

RANDOM_TABLE_SIZE = 512


def inverse_transform(tables: Tables, last: int, origin: int) -> int:
    length = last + 1
    if len(tables.tt) < length:
        tables.tt = [0] * length
    tt = tables.tt
    starts = [0] * 257
    running = 0
    for value in range(256):
        starts[value] = running
        running += tables.unzftab[value]
    ll8 = tables.ll8
    for index in range(length):
        byte = ll8[index]
        target = starts[byte]
        starts[byte] += 1
        check_bounds(target, length, "tt index")
        tt[target] = index
    if origin < 0 or origin >= len(tt):
        raise io_error("Stream corrupted")
    return tt[origin]


def _advance_random(to_go: int, position: int) -> tuple[int, int]:
    if to_go == 0:
        return RNUMS[position] - 1, (position + 1) % RANDOM_TABLE_SIZE
    return to_go - 1, position


def undo_run_lengths(
    tables: Tables, last: int, position: int, randomised: bool
) -> tuple[bytes, JavaStreamError | None]:
    ll8 = tables.ll8
    tt = tables.tt
    out = bytearray()
    index = 0
    current = 256
    count = 0
    to_go = 0
    random_position = 0
    try:
        while index <= last:
            previous = current
            current = ll8[position]
            check_bounds(position, len(tt), "su_tPos")
            position = tt[position]
            if randomised:
                to_go, random_position = _advance_random(to_go, random_position)
                current ^= 1 if to_go == 1 else 0
            index += 1
            out.append(current)
            if current != previous:
                count = 1
                continue
            count += 1
            if count < 4:
                continue
            if not randomised:
                check_bounds(position, len(ll8), "su_tPos")
            repeat = ll8[position]
            if randomised:
                check_bounds(position, len(tt), "su_tPos")
            position = tt[checked_index(position, len(tt))]
            if randomised:
                to_go, random_position = _advance_random(to_go, random_position)
                repeat ^= 1 if to_go == 1 else 0
            out += bytes((current,)) * repeat
            index += 1
            count = 0
    except JavaStreamError as failure:
        return bytes(out), failure
    return bytes(out), None
