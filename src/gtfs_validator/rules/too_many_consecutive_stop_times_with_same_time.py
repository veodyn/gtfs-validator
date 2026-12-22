from __future__ import annotations

from collections.abc import Iterator

from gtfs_validator.context import Context
from gtfs_validator.notices import Notice, Severity
from gtfs_validator.rules._shared.render import hhmmss
from gtfs_validator.rules._shared.stop_time_screen import (
    MAX_CONSECUTIVE_SAME_TIME_STOP_TIMES,
    same_time_runs,
    trips_to_check,
)
from gtfs_validator.rules._shared.stop_time_times import ARRIVAL, DEPARTURE, stream_by_trip
from gtfs_validator.rules.registry import file_rule

CODE = "too_many_consecutive_stop_times_with_same_time"


@file_rule(code=CODE, severity=Severity.INFO)
def check(feed, ctx: Context) -> Iterator[Notice]:
    for trip_id, entries in stream_by_trip(feed, trips_to_check(feed).same_time_run):
        times = ((entry[ARRIVAL], entry[DEPARTURE]) for entry in entries)
        for count, time in same_time_runs(times):
            if count > MAX_CONSECUTIVE_SAME_TIME_STOP_TIMES:
                yield Notice(
                    CODE,
                    Severity.INFO,
                    {"tripId": trip_id, "entityCount": count, "time": hhmmss(time)},
                )
