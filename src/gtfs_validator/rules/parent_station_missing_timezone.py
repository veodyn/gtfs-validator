from __future__ import annotations

from collections.abc import Iterator

from gtfs_validator.context import Context
from gtfs_validator.notices import Notice, Severity
from gtfs_validator.rules._shared.location_types import STATION, location_type_of
from gtfs_validator.rules._shared.stop_coordinates import stops_by_id
from gtfs_validator.rules.registry import file_rule

CODE = "parent_station_missing_timezone"
TIMEZONE = "stop_timezone"


@file_rule(code=CODE, severity=Severity.INFO)
def check(feed, ctx: Context) -> Iterator[Notice]:
    stops = stops_by_id(feed)
    for location in feed.rows("stops.txt"):
        if location_type_of(location) == STATION:
            continue
        parent_id = location.get("parent_station")
        if parent_id is None:
            continue
        parent = stops.get(parent_id)
        if parent is None:
            continue
        if location.get(TIMEZONE) is None or parent.get(TIMEZONE) is not None:
            continue
        yield Notice(
            CODE,
            Severity.INFO,
            {
                "csvRowNumber": location["_row_number"],
                "stopId": location.get("stop_id"),
                "stopTimezone": location[TIMEZONE],
                "parentCsvRowNumber": parent["_row_number"],
                "parentStation": parent_id,
            },
        )
