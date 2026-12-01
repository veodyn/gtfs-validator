from __future__ import annotations

from collections.abc import Iterator

from gtfs_validator.context import Context
from gtfs_validator.notices import Notice, Severity
from gtfs_validator.rules._shared import translation_routes, translations
from gtfs_validator.rules.registry import file_rule

CODE = "translation_unknown_field_value"


@file_rule(code=CODE, severity=Severity.WARNING)
def check(feed, ctx: Context) -> Iterator[Notice]:
    for row in translation_routes.unknown_field_value_rows(feed, translations.rows_of(feed)):
        yield Notice(
            CODE,
            Severity.WARNING,
            {
                "csvRowNumber": row["_row_number"],
                "tableName": row.get(translations.TABLE_NAME) or "",
                "fieldName": row.get(translations.FIELD_NAME) or "",
                "fieldValue": row[translations.FIELD_VALUE],
            },
        )
