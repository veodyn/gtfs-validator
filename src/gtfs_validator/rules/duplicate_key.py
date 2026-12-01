from __future__ import annotations

from collections.abc import Iterator

from gtfs_validator.context import Context
from gtfs_validator.notices import Notice, Severity
from gtfs_validator.rules._shared.licenses import (
    FILENAME,
    LICENSED_TABLE_NAME,
    license_rows,
    normalize_table_name,
)
from gtfs_validator.rules.registry import file_rule

CODE = "duplicate_key"


def _duplicate_license(first: dict, duplicate: dict) -> Notice:
    return Notice(
        CODE,
        Severity.ERROR,
        {
            "filename": FILENAME,
            "oldCsvRowNumber": first["_row_number"],
            "newCsvRowNumber": duplicate["_row_number"],
            "fieldName1": LICENSED_TABLE_NAME,
            "fieldValue1": duplicate.get(LICENSED_TABLE_NAME) or "",
        },
    )


@file_rule(code=CODE, severity=Severity.ERROR)
def check(feed, ctx: Context) -> Iterator[Notice]:
    first_feed_wide: dict | None = None
    first_by_normalized_name: dict[str, dict] = {}
    for row in license_rows(feed):
        table_name = row.get(LICENSED_TABLE_NAME)
        if table_name is None:
            if first_feed_wide is None:
                first_feed_wide = row
            else:
                yield _duplicate_license(first_feed_wide, row)
            continue
        first = first_by_normalized_name.setdefault(normalize_table_name(table_name), row)
        if first is not row and first[LICENSED_TABLE_NAME] != table_name:
            yield _duplicate_license(first, row)
