from __future__ import annotations

from collections.abc import Iterator

from gtfs_validator.context import Context
from gtfs_validator.notices import Notice, Severity
from gtfs_validator.rules._shared.render import hhmmss
from gtfs_validator.rules._shared.stop_time_times import ARRIVAL, DEPARTURE, stream_by_trip
from gtfs_validator.rules.registry import file_rule

CODE = "too_many_consecutive_stop_times_with_same_time"
MAX_CONSECUTIVE_SAME_TIME_STOP_TIMES = 5


@file_rule(code=CODE, severity=Severity.INFO)
def check(feed, ctx: Context) -> Iterator[Notice]:
    for trip_id, entries in stream_by_trip(feed):
        for count, time in _runs(entries):
            if count > MAX_CONSECUTIVE_SAME_TIME_STOP_TIMES:
                yield Notice(
                    CODE,
                    Severity.INFO,
                    {"tripId": trip_id, "entityCount": count, "time": hhmmss(time)},
                )


def _runs(entries: list[dict]) -> Iterator[tuple[int, int]]:
    previous_departure: int | None = None
    potentially_same = 0
    fully_specified_same = 0
    for entry in entries:
        arrival, departure = entry[ARRIVAL], entry[DEPARTURE]
        if arrival is None or departure is None:
            potentially_same += 1
            continue
        if previous_departure == arrival == departure:
            potentially_same += 1
            fully_specified_same = potentially_same
        else:
            if previous_departure is not None:
                yield fully_specified_same, previous_departure
            potentially_same = 1
            fully_specified_same = 1
        previous_departure = departure
    if previous_departure is not None:
        yield fully_specified_same, previous_departure
