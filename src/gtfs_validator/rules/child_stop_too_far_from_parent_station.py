from __future__ import annotations

from collections.abc import Iterator

from gtfs_validator.context import Context
from gtfs_validator.notices import Notice, Severity
from gtfs_validator.rules._shared.parent_station_distance import (
    TOO_FAR_THRESHOLD_METERS,
    distant_children,
)
from gtfs_validator.rules.registry import file_rule

CODE = "child_stop_too_far_from_parent_station"


@file_rule(code=CODE, severity=Severity.WARNING)
def check(feed, ctx: Context) -> Iterator[Notice]:
    for context in distant_children(feed):
        if context["distance"] > TOO_FAR_THRESHOLD_METERS:
            yield Notice(CODE, Severity.WARNING, context)
