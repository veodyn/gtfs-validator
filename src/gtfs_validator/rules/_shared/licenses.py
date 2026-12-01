from __future__ import annotations

import json
from collections.abc import Iterator
from functools import lru_cache
from importlib.resources import files

from gtfs_validator.javatext import ascii_to_lower
from gtfs_validator.schema import KNOWN_FILES

FILENAME = "licenses.txt"
LICENSED_TABLE_NAME = "licensed_table_name"
LICENSE_SPDX_ID = "license_spdx_id"
CUSTOM_LICENSE_URL = "custom_license_url"
GEOJSON_FILENAME = "locations.geojson"
GEOJSON_TABLE_NAME = "locations"


@lru_cache(maxsize=1)
def _deprecated_by_lowercase_id() -> dict[str, bool]:
    raw = json.loads(
        files("gtfs_validator.data").joinpath("spdx_licenses.json").read_text(encoding="utf-8")
    )
    return {
        ascii_to_lower(license_id): deprecated
        for license_id, deprecated in raw["deprecated_by_license_id"].items()
    }


def is_known_spdx_id(license_id: str) -> bool:
    return ascii_to_lower(license_id) in _deprecated_by_lowercase_id()


def is_deprecated_spdx_id(license_id: str) -> bool:
    return _deprecated_by_lowercase_id().get(ascii_to_lower(license_id), False)


def normalize_table_name(table_name: str) -> str:
    normalized = ascii_to_lower(table_name)
    return GEOJSON_TABLE_NAME if normalized == GEOJSON_FILENAME else normalized


def is_known_table_name(table_name: str) -> bool:
    return (
        normalize_table_name(table_name) == GEOJSON_TABLE_NAME
        or ascii_to_lower(table_name + ".txt") in KNOWN_FILES
    )


def license_rows(feed) -> Iterator[dict]:
    if feed.whole_feed_failed():
        return iter(())
    return feed.rows(FILENAME)
