from __future__ import annotations

import re
import string
import unicodedata
from dataclasses import dataclass
from functools import lru_cache

ALPHA = frozenset(string.ascii_letters)
DIGIT = frozenset(string.digits)
HEX = frozenset(string.hexdigits)
ALPHANUM = ALPHA | DIGIT
UNRESERVED = ALPHANUM | frozenset("-_.!~*'()")
URIC = UNRESERVED | frozenset(";/?:@&=+$,[]")
PATH = UNRESERVED | frozenset(":@&=+$,;/")
USERINFO = UNRESERVED | frozenset(";:&=+$,")
REG_NAME = UNRESERVED | frozenset("$,;:@&=+")
SCHEME = ALPHANUM | frozenset("+-.")
SCOPE_ID = ALPHANUM | frozenset("_.")
JAVA_SPACE_CATEGORIES = frozenset({"Zs", "Zl", "Zp"})
MAX_JAVA_INT = 2**31 - 1
IPV6_BYTES = 16
MAX_HEX_DIGITS = 4
MALFORMED_ESCAPE = -1
NO_SEQUENCE = -1


@dataclass(frozen=True)
class UriParts:
    scheme: str | None
    authority: str | None
    path: str | None
    query: str | None
    fragment: str | None


def _is_iso_control(char: str) -> bool:
    code = ord(char)
    return code <= 0x1F or 0x7F <= code <= 0x9F


def _is_other(char: str) -> bool:
    return (
        ord(char) > 128
        and unicodedata.category(char) not in JAVA_SPACE_CATEGORIES
        and not _is_iso_control(char)
    )


def _scan(value: str, start: int, end: int, allowed: frozenset[str]) -> int:
    position = start
    while position < end:
        char = value[position]
        if char in allowed:
            position += 1
        elif char == "%":
            escape = value[position + 1 : position + 3]
            if position + 3 > end or len(escape) != 2 or not set(escape) <= HEX:
                return MALFORMED_ESCAPE
            position += 3
        elif _is_other(char):
            position += 1
        else:
            break
    return position


@lru_cache(maxsize=16)
def _plain_run(allowed: frozenset[str]) -> re.Pattern[str]:
    return re.compile(f"[{re.escape(''.join(sorted(allowed)))}]*")


@lru_cache(maxsize=16)
def _any_of(stops: str) -> re.Pattern[str]:
    return re.compile(f"[{re.escape(stops)}]")


def _check(value: str, start: int, end: int, allowed: frozenset[str]) -> bool:
    if _plain_run(allowed).fullmatch(value, start, end):
        return True
    return _scan(value, start, end, allowed) == end


def _find(value: str, start: int, end: int, stops: str) -> int:
    found = _any_of(stops).search(value, start, end)
    return end if found is None else found.start()


def _is_ipv4(value: str) -> bool:
    octets = value.split(".")
    return len(octets) == 4 and all(
        octet and set(octet) <= DIGIT and int(octet) <= 255 for octet in octets
    )


class _IPv6Reference:
    def __init__(self, value: str) -> None:
        self.value = value
        self.end = len(value)
        self.byte_count = 0

    def _hex_run(self, start: int) -> int:
        position = start
        while position < self.end and self.value[position] in HEX:
            position += 1
        return position

    def _take_ipv4(self, start: int) -> int | None:
        if not _is_ipv4(self.value[start:]):
            return None
        self.byte_count += 4
        return self.end

    def _hex_sequence(self, start: int) -> int | None:
        stop = self._hex_run(start)
        if stop <= start or self.value[stop : stop + 1] == ".":
            return NO_SEQUENCE
        if stop > start + MAX_HEX_DIGITS:
            return None
        self.byte_count += 2
        position = stop
        while position < self.end and self.value[position] == ":":
            if self.value[position + 1 : position + 2] == ":":
                break
            stop = self._hex_run(position + 1)
            if stop <= position + 1:
                return None
            if self.value[stop : stop + 1] == ".":
                break
            if stop > position + 1 + MAX_HEX_DIGITS:
                return None
            self.byte_count += 2
            position = stop
        return position

    def _hex_post(self, start: int) -> int | None:
        if start == self.end:
            return start
        sequence = self._hex_sequence(start)
        if sequence is None:
            return None
        if sequence > start:
            if self.value[sequence : sequence + 1] == ":":
                return self._take_ipv4(sequence + 1)
            return sequence
        return self._take_ipv4(start)

    def parse(self) -> bool:
        compressed = False
        sequence = self._hex_sequence(0)
        if sequence is None:
            return False
        position: int | None = 0
        if sequence > 0:
            position = sequence
            if self.value.startswith("::", position):
                compressed = True
                position = self._hex_post(position + 2)
            elif self.value[position : position + 1] == ":":
                position = self._take_ipv4(position + 1)
        elif self.value.startswith("::"):
            compressed = True
            position = self._hex_post(2)
        if position is None or position < self.end:
            return False
        if self.byte_count > IPV6_BYTES:
            return False
        if not compressed:
            return self.byte_count == IPV6_BYTES
        return self.byte_count != IPV6_BYTES


def _is_valid_port(port: str) -> bool:
    return not port or (set(port) <= DIGIT and int(port) <= MAX_JAVA_INT)


def _is_bracketed_server(authority: str) -> bool:
    position = 0
    userinfo_end = authority.find("@")
    if userinfo_end >= 0:
        if not _check(authority, 0, userinfo_end, USERINFO):
            return False
        position = userinfo_end + 1
    if authority[position : position + 1] != "[":
        return False
    close = authority.find("]", position + 1)
    if close <= position + 1:
        return False
    address, zone_marker, zone = authority[position + 1 : close].partition("%")
    if not _IPv6Reference(address).parse():
        return False
    if zone_marker and (not zone or not set(zone) <= SCOPE_ID):
        return False
    rest = authority[close + 1 :]
    if not rest:
        return True
    return rest[0] == ":" and _is_valid_port(rest[1:])


def _is_valid_authority(authority: str) -> bool:
    if _plain_run(REG_NAME).fullmatch(authority):
        return True
    registry_end = _scan(authority, 0, len(authority), REG_NAME)
    if registry_end == MALFORMED_ESCAPE:
        return False
    return registry_end == len(authority) or _is_bracketed_server(authority)


def _hierarchical(value: str, start: int) -> tuple[int, str | None, str, str | None] | None:
    end = len(value)
    position = start
    authority = None
    if value.startswith("//", position):
        position += 2
        authority_end = _find(value, position, end, "/?#")
        if authority_end > position:
            authority = value[position:authority_end]
            if not _is_valid_authority(authority):
                return None
            position = authority_end
        elif authority_end >= end:
            return None
    path_end = _find(value, position, end, "?#")
    if not _check(value, position, path_end, PATH):
        return None
    path = value[position:path_end]
    position = path_end
    query = None
    if value[position : position + 1] == "?":
        query_end = _find(value, position + 1, end, "#")
        if not _check(value, position + 1, query_end, URIC):
            return None
        query = value[position + 1 : query_end]
        position = query_end
    return position, authority, path, query


def _scheme_end(value: str) -> int | None:
    for position, char in enumerate(value):
        if char in "/?#":
            return None
        if char == ":":
            return position
    return None


def parse(value: str) -> UriParts | None:
    end = len(value)
    scheme = None
    authority = path = query = None
    colon = _scheme_end(value)
    if colon is not None:
        if colon == 0 or value[0] not in ALPHA or not set(value[1:colon]) <= SCHEME:
            return None
        scheme = value[:colon]
        position = colon + 1
        if value[position : position + 1] == "/":
            parts = _hierarchical(value, position)
            if parts is None:
                return None
            position, authority, path, query = parts
        else:
            opaque_end = _find(value, position, end, "#")
            if opaque_end <= position or not _check(value, position, opaque_end, URIC):
                return None
            position = opaque_end
    else:
        parts = _hierarchical(value, 0)
        if parts is None:
            return None
        position, authority, path, query = parts
    fragment = None
    if value[position : position + 1] == "#":
        if not _check(value, position + 1, end, URIC):
            return None
        fragment = value[position + 1 :]
        position = end
    if position < end:
        return None
    return UriParts(scheme, authority, path, query, fragment)
