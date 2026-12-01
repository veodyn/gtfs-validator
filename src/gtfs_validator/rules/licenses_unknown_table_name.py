from __future__ import annotations

from collections.abc import Iterator

from gtfs_validator.context import Context
from gtfs_validator.notices import Notice, Severity
from gtfs_validator.rules._shared.licenses import (
    FILENAME,
    LICENSED_TABLE_NAME,
    is_known_table_name,
    license_rows,
)
from gtfs_validator.rules.registry import file_rule

CODE = "licenses_unknown_table_name"


@file_rule(code=CODE, severity=Severity.WARNING)
def check(feed, ctx: Context) -> Iterator[Notice]:
    for row in license_rows(feed):
        table_name = row.get(LICENSED_TABLE_NAME)
        if table_name is not None and not is_known_table_name(table_name):
            yield Notice(
                CODE,
                Severity.WARNING,
                {
                    "csvRowNumber": row["_row_number"],
                    "fieldName": LICENSED_TABLE_NAME,
                    "fieldValue": table_name,
                    "filename": FILENAME,
                },
            )
