from __future__ import annotations

from collections.abc import Iterator

from gtfs_validator.context import Context
from gtfs_validator.notices import Notice, Severity
from gtfs_validator.rules._shared.licenses import (
    CUSTOM_LICENSE_URL,
    FILENAME,
    LICENSE_SPDX_ID,
    license_rows,
)
from gtfs_validator.rules.registry import file_rule

CODE = "forbidden_license_spdx_id_or_custom_license_url"


@file_rule(code=CODE, severity=Severity.ERROR)
def check(feed, ctx: Context) -> Iterator[Notice]:
    for row in license_rows(feed):
        if row.get(LICENSE_SPDX_ID) is not None and row.get(CUSTOM_LICENSE_URL) is not None:
            yield Notice(
                CODE,
                Severity.ERROR,
                {"csvRowNumber": row["_row_number"], "filename": FILENAME},
            )
