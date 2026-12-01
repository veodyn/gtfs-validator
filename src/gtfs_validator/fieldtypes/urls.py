from __future__ import annotations

import re
from urllib.parse import unquote_plus

from gtfs_validator.fieldtypes import javauri
from gtfs_validator.fieldtypes.domains import is_valid_host, unicode_to_ascii
from gtfs_validator.fieldtypes.inet6 import is_valid_ipv6

_SCHEME_RE = re.compile(r"\A[a-zA-Z][a-zA-Z0-9+\-.]*\Z")
ALLOWED_SCHEMES = frozenset({"http", "https", "ftp"})

_USERINFO_CHARS = r"A-Za-z0-9!$%&'()*+,;=._~-"
_USERINFO_FIELD = rf"[{_USERINFO_CHARS}]+(?::[{_USERINFO_CHARS}]*)?@"
_AUTHORITY_RE = re.compile(
    rf"\A(?:{_USERINFO_FIELD})?(?:\[([0-9a-fA-F:.]+)\]|([A-Za-z0-9.\-]*))(?::(\d*))?(.*)?\Z",
    re.DOTALL | re.ASCII,
)
_PATH_RE = re.compile(r"\A(?:/[-\w:@&?=+,.!/~*'%$_;()]*)?\Z", re.ASCII)
_QUERY_RE = re.compile(r"\A\S*\Z", re.ASCII)

MAX_PORT = 65535
JAVA_TRIMMED = "".join(chr(code) for code in range(0x21))


def _is_valid_scheme(scheme: str | None) -> bool:
    if scheme is None or not _SCHEME_RE.match(scheme):
        return False
    return scheme.lower() in ALLOWED_SCHEMES


def _is_valid_port(port: str | None) -> bool:
    if port is None or not port.strip(JAVA_TRIMMED):
        return True
    return int(port) <= MAX_PORT


def _is_valid_authority(authority: str | None) -> bool:
    if authority is None:
        return False
    match = _AUTHORITY_RE.match(unicode_to_ascii(authority))
    if not match:
        return False
    ipv6, host, port, extra = match.groups()
    if ipv6 is not None:
        if not is_valid_ipv6(ipv6):
            return False
    elif not is_valid_host(host):
        return False
    if not _is_valid_port(port):
        return False
    return not (extra or "").strip(JAVA_TRIMMED)


def _normalize(path: str) -> str:
    resolved: list[str] = []
    for segment in path.split("/")[1:]:
        if segment == ".":
            continue
        if segment == ".." and resolved and resolved[-1] != "..":
            resolved.pop()
            continue
        resolved.append(segment)
    return "/" + "/".join(resolved)


def _is_valid_path(path: str | None) -> bool:
    if path is None or not _PATH_RE.match(path):
        return False
    decoded = unquote_plus(path, errors="replace")
    if decoded:
        normalised = _normalize(decoded)
        if normalised.startswith("/../") or normalised == "/..":
            return False
    return "//" not in decoded


def is_valid_url(value: str) -> bool:
    parts = javauri.parse(value)
    if parts is None or not _is_valid_scheme(parts.scheme):
        return False
    if not _is_valid_authority(parts.authority):
        return False
    if not _is_valid_path(parts.path):
        return False
    return parts.query is None or bool(_QUERY_RE.match(parts.query))
