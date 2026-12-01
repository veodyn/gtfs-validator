from __future__ import annotations

import re

from gtfs_validator.fieldtypes.domains import is_valid_ipv4

MAX_PREFIX_BITS = 128
MAX_HEX_GROUPS = 8
MAX_HEX_DIGITS_PER_GROUP = 4
HEX_DIGITS = frozenset("0123456789abcdefABCDEF")
JAVA_TRIMMED = "".join(chr(code) for code in range(0x21))

_PREFIX_DIGITS_RE = re.compile(r"\A\d{1,3}\Z", re.ASCII)
_ZONE_ID_RE = re.compile(r"\A[^\s/%]+\Z", re.ASCII)


def _java_split(value: str, separator: str) -> list[str]:
    if separator not in value:
        return [value]
    parts = value.split(separator)
    while parts and parts[-1] == "":
        parts.pop()
    return parts


def _is_blank(value: str) -> bool:
    return value.strip(JAVA_TRIMMED) == ""


def _prefix_is_valid(prefix: str) -> bool:
    return bool(_PREFIX_DIGITS_RE.match(prefix)) and int(prefix) <= MAX_PREFIX_BITS


def _groups(address: str, compressed: bool) -> list[str]:
    groups = _java_split(address, ":")
    if compressed:
        if address.endswith("::"):
            groups.append("")
        elif address.startswith("::") and groups:
            groups.pop(0)
    return groups


def _is_valid_hex_group(group: str) -> bool:
    return len(group) <= MAX_HEX_DIGITS_PER_GROUP and all(char in HEX_DIGITS for char in group)


def _count_valid_groups(groups: list[str]) -> int | None:
    valid = 0
    empty_run = 0
    for index, group in enumerate(groups):
        if _is_blank(group):
            empty_run += 1
            if empty_run > 1:
                return None
        else:
            empty_run = 0
            if index == len(groups) - 1 and "." in group:
                if not is_valid_ipv4(group):
                    return None
                valid += 2
                continue
            if not _is_valid_hex_group(group):
                return None
        valid += 1
    return valid


def is_valid_ipv6(value: str) -> bool:
    with_prefix = value.split("/")
    if len(with_prefix) > 2:
        return False
    if len(with_prefix) == 2 and not _prefix_is_valid(with_prefix[1]):
        return False
    with_zone = with_prefix[0].split("%")
    if len(with_zone) > 2 or (len(with_zone) == 2 and not _ZONE_ID_RE.match(with_zone[1])):
        return False
    address = with_zone[0]
    compressed = "::" in address
    if compressed and address.find("::") != address.rfind("::"):
        return False
    if address.startswith(":") and not address.startswith("::"):
        return False
    if address.endswith(":") and not address.endswith("::"):
        return False
    groups = _groups(address, compressed)
    if len(groups) > MAX_HEX_GROUPS:
        return False
    valid = _count_valid_groups(groups)
    if valid is None or valid > MAX_HEX_GROUPS:
        return False
    return valid == MAX_HEX_GROUPS or compressed
