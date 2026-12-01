from __future__ import annotations

import re

from gtfs_validator.fieldtypes.domains import is_valid_domain, is_valid_ipv4
from gtfs_validator.fieldtypes.inet6 import is_valid_ipv6

MAX_LOCAL_LENGTH = 64

_EMAIL_RE = re.compile(r"\A(.+)@(\S+)\Z", re.DOTALL | re.ASCII)

_CONTROL = r"\x00-\x1f\x7f-\x9f"
_SPECIAL_CHARS = rf"{_CONTROL}()<>@,;:'\\\".\[\]"
_VALID_CHARS = rf"(?:\\[^{_CONTROL}]|[^\s{_SPECIAL_CHARS}])"
_QUOTED_USER = rf'"(?:\\"|[^"{_CONTROL}])*"'
_WORD = rf"(?:(?:{_VALID_CHARS}|')+|{_QUOTED_USER})"
_USER_RE = re.compile(rf"\A{_WORD}(?:\.{_WORD})*\Z", re.ASCII)

_IP_LITERAL_RE = re.compile(r"\A\[((?i:IPv6:))?(.*)\]\Z", re.DOTALL)


def _is_valid_domain_part(domain: str) -> bool:
    literal = _IP_LITERAL_RE.match(domain)
    if literal:
        if literal.group(1) is not None:
            return is_valid_ipv6(literal.group(2))
        return is_valid_ipv4(literal.group(2))
    return is_valid_domain(domain)


def is_valid_email(value: str) -> bool:
    if value.endswith("."):
        return False
    match = _EMAIL_RE.match(value)
    if not match:
        return False
    local, domain = match.groups()
    if len(local) > MAX_LOCAL_LENGTH or not _USER_RE.match(local):
        return False
    return _is_valid_domain_part(domain)
