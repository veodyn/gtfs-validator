from __future__ import annotations

from collections.abc import Iterator

from gtfs_validator.context import Context
from gtfs_validator.notices import Notice, Severity
from gtfs_validator.rules._shared.stop_station_distance import close_pair_notices
from gtfs_validator.rules.registry import file_rule

CODE = "stop_too_close_to_non_parent_station"


@file_rule(code=CODE, severity=Severity.WARNING)
def check(feed, ctx: Context) -> Iterator[Notice]:
    for code, context in close_pair_notices(feed):
        if code == CODE:
            yield Notice(CODE, Severity.WARNING, context)
