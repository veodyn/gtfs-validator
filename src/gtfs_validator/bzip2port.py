from __future__ import annotations

from gtfs_validator.bitinput import BitInput
from gtfs_validator.bzip2output import inverse_transform, undo_run_lengths
from gtfs_validator.bzip2tables import (
    BASE_BLOCK_SIZE,
    BLOCK_MAGIC,
    END_MAGIC,
    G_SIZE,
    MAX_ALPHA_SIZE,
    MAX_SELECTORS,
    N_GROUPS,
    RUNA,
    RUNB,
    Tables,
    block_crc,
    check_bounds,
    decode_tables,
    int32,
)
from gtfs_validator.javaio import BufferedSource, io_error


class CommonsBzip2:
    def __init__(self, source: BufferedSource) -> None:
        self._bits = BitInput(source, little_endian=False)
        self._tables: Tables | None = None
        self._ended = False
        self._block_size = 0
        self._combined = 0
        self._stored_block_crc = 0
        self._randomised = False
        self._last = -1
        self._orig_ptr = 0
        self._in_use_count = 0
        self._output = b""
        self._error: Exception | None = None
        self._position = 0
        self._block_open = False
        self._init()
        self._init_block()

    def _r(self, count: int) -> int:
        value = self._bits.read_bits(count)
        if value < 0:
            raise io_error("Unexpected end of stream")
        return value

    def _init(self) -> None:
        magic = [self._bits.read_bits(8) for _ in range(3)]
        if magic != [ord("B"), ord("Z"), ord("h")]:
            raise io_error("Stream is not in the BZip2 format")
        size = self._bits.read_bits(8)
        if size < ord("1") or size > ord("9"):
            raise io_error("BZip2 block size is invalid")
        self._block_size = size - ord("0")
        self._combined = 0

    def _init_block(self) -> None:
        magic = 0
        for _ in range(6):
            magic = (magic << 8) | self._r(8)
        if magic == END_MAGIC:
            stored = self._r(32)
            self._ended = True
            self._tables = None
            if stored != self._combined:
                raise io_error("BZip2 CRC error")
            return
        if magic != BLOCK_MAGIC:
            self._ended = True
            raise io_error("Bad block header")
        self._stored_block_crc = self._r(32)
        self._randomised = self._r(1) == 1
        if self._tables is None:
            self._tables = Tables(self._block_size)
        self._move_to_front_decode()
        self._block_open = False

    def _receive_symbol_map(self) -> int:
        tables = self._tables
        in_use16 = 0
        for index in range(16):
            if self._r(1):
                in_use16 |= 1 << index
        tables.in_use = [False] * 256
        for index in range(16):
            if in_use16 & (1 << index):
                for offset in range(16):
                    if self._r(1):
                        tables.in_use[(index << 4) + offset] = True
        count = 0
        for value in range(256):
            if tables.in_use[value]:
                tables.seq_to_unseq[count] = value
                count += 1
        self._in_use_count = count
        return count + 2

    def _receive_tables(self) -> None:
        alpha_size = self._receive_symbol_map()
        groups = self._r(3)
        selectors = self._r(15)
        check_bounds(alpha_size, MAX_ALPHA_SIZE + 1, "alphaSize")
        check_bounds(groups, N_GROUPS + 1, "nGroups")
        self._receive_selectors(groups, selectors)
        self._receive_lengths(groups, alpha_size)

    def _receive_selectors(self, groups: int, selectors: int) -> None:
        tables = self._tables
        for index in range(selectors):
            run = 0
            while self._r(1):
                run += 1
            if index < MAX_SELECTORS:
                tables.selector_mtf[index] = run & 0xFF
        positions = tables.positions
        for value in range(groups):
            positions[value] = value
        for index in range(min(selectors, MAX_SELECTORS)):
            value = tables.selector_mtf[index]
            check_bounds(value, N_GROUPS, "selectorMtf")
            chosen = positions[value]
            positions[1 : value + 1] = positions[0:value]
            positions[0] = chosen
            tables.selector[index] = chosen

    def _receive_lengths(self, groups: int, alpha_size: int) -> None:
        tables = self._tables
        for group in range(groups):
            current = self._r(5)
            lengths = tables.lengths[group]
            for symbol in range(alpha_size):
                while self._r(1):
                    current += -1 if self._r(1) else 1
                lengths[symbol] = current & 0xFFFF
        for group in range(groups):
            lengths = tables.lengths[group][:alpha_size]
            minimum = min(32, *lengths)
            maximum = max(0, *lengths)
            decode_tables(
                tables.limit[group],
                tables.base[group],
                tables.perm[group],
                tables.lengths[group],
                minimum,
                maximum,
                alpha_size,
            )
            tables.min_lens[group] = minimum

    def _symbol(self, group: int) -> int:
        tables = self._tables
        limit = tables.limit[group]
        size = tables.min_lens[group]
        check_bounds(size, MAX_ALPHA_SIZE, "zn")
        vector = int32(self._r(size))
        while vector > limit[size]:
            size += 1
            check_bounds(size, MAX_ALPHA_SIZE, "zn")
            vector = int32((vector << 1) | self._r(1))
        index = int32(vector - tables.base[group][size])
        check_bounds(index, MAX_ALPHA_SIZE, "zvec")
        return tables.perm[group][index]

    def _group(self, number: int) -> int:
        check_bounds(number, MAX_SELECTORS, "groupNo")
        group = self._tables.selector[number]
        check_bounds(group, N_GROUPS, "zt")
        return group

    def _move_to_front_decode(self) -> None:
        tables = self._tables
        self._orig_ptr = self._r(24)
        self._receive_tables()
        ll8 = tables.ll8
        unzftab = [0] * 256
        tables.unzftab = unzftab
        recent = list(range(256))
        limit_last = self._block_size * BASE_BLOCK_SIZE
        group_number = 0
        group_position = G_SIZE - 1
        end_of_block = self._in_use_count + 1
        group = self._group(0)
        following = self._symbol(group)
        last = -1
        while following != end_of_block:
            if following in (RUNA, RUNB):
                run = -1
                weight = 1
                while following in (RUNA, RUNB):
                    run = int32(run + (weight if following == RUNA else weight << 1))
                    if group_position == 0:
                        group_position = G_SIZE - 1
                        group_number += 1
                        group = self._group(group_number)
                    else:
                        group_position -= 1
                    following = self._symbol(group)
                    weight = int32(weight << 1)
                check_bounds(run, len(ll8), "s")
                symbol = recent[0]
                check_bounds(symbol, 256, "yy")
                byte = tables.seq_to_unseq[symbol]
                unzftab[byte] += run + 1
                start = last + 1
                last += run + 1
                check_bounds(last, len(ll8), "lastShadow")
                ll8[start : last + 1] = bytes((byte,)) * (run + 1)
                if last >= limit_last:
                    raise io_error(
                        f"Block overrun while expanding RLE in MTF, {last} exceeds {limit_last}"
                    )
                continue
            last += 1
            if last >= limit_last:
                raise io_error(f"Block overrun in MTF, {last} exceeds {limit_last}")
            check_bounds(following, 257, "nextSym")
            symbol = recent.pop(following - 1)
            recent.insert(0, symbol)
            byte = tables.seq_to_unseq[symbol]
            unzftab[byte] += 1
            ll8[last] = byte
            if group_position == 0:
                group_position = G_SIZE - 1
                group_number += 1
                group = self._group(group_number)
            else:
                group_position -= 1
            following = self._symbol(group)
        self._last = last

    def _setup_block(self) -> None:
        position = inverse_transform(self._tables, self._last, self._orig_ptr)
        self._output, self._error = undo_run_lengths(
            self._tables, self._last, position, self._randomised
        )
        self._position = 0
        self._block_open = True

    def _end_block(self) -> None:
        computed = block_crc(self._output)
        rotated = ((self._combined << 1) | (self._combined >> 31)) & 0xFFFFFFFF
        if computed != self._stored_block_crc:
            self._combined = rotated ^ self._stored_block_crc
            raise io_error("BZip2 CRC error")
        self._combined = rotated ^ computed

    def read(self, size: int) -> bytes:
        out = bytearray()
        while len(out) < size:
            if self._block_open:
                taken = self._output[self._position : self._position + size - len(out)]
                if taken:
                    out += taken
                    self._position += len(taken)
                    continue
                if self._error is not None:
                    raise self._error
                self._block_open = False
                self._end_block()
                self._init_block()
                continue
            if self._ended:
                break
            self._setup_block()
        return bytes(out)
