from __future__ import annotations

from collections.abc import Iterator

from gtfs_validator.context import Context
from gtfs_validator.notices import Notice, Severity
from gtfs_validator.rules._shared.licenses import (
    FILENAME,
    LICENSE_SPDX_ID,
    is_deprecated_spdx_id,
    license_rows,
)
from gtfs_validator.rules.registry import file_rule

CODE = "deprecated_license_spdx_id"


@file_rule(code=CODE, severity=Severity.WARNING)
def check(feed, ctx: Context) -> Iterator[Notice]:
    for row in license_rows(feed):
        license_id = row.get(LICENSE_SPDX_ID)
        if license_id is not None and is_deprecated_spdx_id(license_id):
            yield Notice(
                CODE,
                Severity.WARNING,
                {
                    "csvRowNumber": row["_row_number"],
                    "fieldName": LICENSE_SPDX_ID,
                    "fieldValue": license_id,
                    "filename": FILENAME,
                },
            )
