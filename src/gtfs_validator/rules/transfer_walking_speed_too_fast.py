from __future__ import annotations

from collections.abc import Iterator

from gtfs_validator.context import Context
from gtfs_validator.notices import Notice, Severity
from gtfs_validator.rules._shared.stop_coordinates import (
    STOPS,
    optional_coordinates_of,
    stops_by_id,
)
from gtfs_validator.rules.registry import file_rule
from gtfs_validator.s2earth import distance_meters

CODE = "transfer_walking_speed_too_fast"
TRANSFERS = "transfers.txt"
FROM_STOP = "from_stop_id"
TO_STOP = "to_stop_id"
MIN_TRANSFER_TIME = "min_transfer_time"
FAST_WALKING_SPEED_METERS_PER_SECOND = 2.0
REQUIRED_TRANSFER_COLUMNS = (FROM_STOP, TO_STOP, MIN_TRANSFER_TIME)


def _validator_applies(feed) -> bool:
    return all(feed.has_column(TRANSFERS, column) for column in REQUIRED_TRANSFER_COLUMNS) and (
        feed.has_column(STOPS, "stop_id")
    )


def _is_measurable(row: dict) -> bool:
    minimum = row.get(MIN_TRANSFER_TIME)
    return (
        bool(row.get(FROM_STOP)) and bool(row.get(TO_STOP)) and minimum is not None and minimum >= 0
    )


def _notice(row: dict, distance: float) -> Notice:
    return Notice(
        CODE,
        Severity.INFO,
        {
            "csvRowNumber": row["_row_number"],
            "fromStopId": row[FROM_STOP],
            "toStopId": row[TO_STOP],
            "minTransferTime": row[MIN_TRANSFER_TIME],
            "stopDistance": distance,
        },
    )


@file_rule(code=CODE, severity=Severity.INFO)
def check(feed, ctx: Context) -> Iterator[Notice]:
    if not _validator_applies(feed):
        return
    stops = stops_by_id(feed)
    for row in feed.rows(TRANSFERS):
        if not _is_measurable(row):
            continue
        start = optional_coordinates_of(stops, row[FROM_STOP])
        end = optional_coordinates_of(stops, row[TO_STOP])
        if start is None or end is None:
            continue
        distance = distance_meters(start[0], start[1], end[0], end[1])
        if distance / FAST_WALKING_SPEED_METERS_PER_SECOND > row[MIN_TRANSFER_TIME]:
            yield _notice(row, distance)
