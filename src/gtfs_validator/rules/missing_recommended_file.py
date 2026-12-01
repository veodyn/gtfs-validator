from __future__ import annotations

from collections.abc import Iterator

from gtfs_validator.context import Context
from gtfs_validator.notices import Notice, Severity
from gtfs_validator.rules.registry import file_rule

CODE = "missing_recommended_file"
SHAPES = "shapes.txt"
STOP_TIMES = "stop_times.txt"
LOCATION_GROUPS = "location_groups.txt"


@file_rule(code=CODE, severity=Severity.WARNING)
def check(feed, ctx: Context) -> Iterator[Notice]:
    if feed.whole_feed_failed():
        return
    if _has_any_row(feed, SHAPES):
        return
    if _has_zone_based_drt(feed) or _has_fixed_stops_drt(feed):
        return
    yield Notice(CODE, Severity.WARNING, {"filename": SHAPES})


def _has_any_row(feed, filename: str) -> bool:
    if feed.is_missing(filename):
        return False
    return any(True for _ in feed.rows(filename))


def _has_zone_based_drt(feed) -> bool:
    return _has_stop_time_with_only(feed, "location_id")


def _has_fixed_stops_drt(feed) -> bool:
    return _has_any_row(feed, LOCATION_GROUPS) and _has_stop_time_with_only(
        feed, "location_group_id"
    )


def _has_stop_time_with_only(feed, column: str) -> bool:
    if feed.is_missing(STOP_TIMES):
        return False
    return any(
        row.get("trip_id") is not None and row.get(column) is not None
        for row in feed.rows_where_all_null(STOP_TIMES, ("stop_id",))
    )
