from __future__ import annotations

from collections.abc import Iterable, Iterator
from operator import eq, lt
from typing import NamedTuple

from gtfs_validator.rules._shared import stop_time_trips

SEQUENCE = "stop_sequence"
ARRIVAL = "arrival_time"
DEPARTURE = "departure_time"
MAX_CONSECUTIVE_SAME_TIME_STOP_TIMES = 5
_CACHE_KEY = "stop_time_screen.trips"

Times = tuple[int | None, int | None]


class TripsToCheck(NamedTuple):
    same_time_run: set[str]
    arrival_before_departure: set[str]
    one_time_without_the_other: set[str]
    edge_without_a_time: set[str]


def trips_to_check(feed) -> TripsToCheck:
    cached = feed.cache.get(_CACHE_KEY)
    if cached is None:
        cached = feed.cache[_CACHE_KEY] = _screened(feed)
    return cached


def _screened(feed) -> TripsToCheck:
    found = TripsToCheck(set(), set(), set(), set())
    for trip_id, rows in stop_time_trips.stream_values(feed, (SEQUENCE, ARRIVAL, DEPARTURE)):
        if None in rows[0][1:] or None in rows[-1][1:]:
            found.edge_without_a_time.add(trip_id)
        times = [
            (arrival, departure) for sequence, arrival, departure in rows if sequence is not None
        ]
        if not times:
            continue
        arrivals, departures = zip(*times, strict=True)
        if None in arrivals or None in departures:
            _screen_partly_timed(found, trip_id, times)
            continue
        if any(map(lt, arrivals[1:], departures)):
            found.arrival_before_departure.add(trip_id)
        if any(map(eq, departures, departures[MAX_CONSECUTIVE_SAME_TIME_STOP_TIMES:])):
            found.same_time_run.add(trip_id)
    return found


def _screen_partly_timed(found: TripsToCheck, trip_id: str, times: list[Times]) -> None:
    if any((arrival is None) != (departure is None) for arrival, departure in times):
        found.one_time_without_the_other.add(trip_id)
    if _arrives_before_leaving(times):
        found.arrival_before_departure.add(trip_id)
    if any(count > MAX_CONSECUTIVE_SAME_TIME_STOP_TIMES for count, _ in same_time_runs(times)):
        found.same_time_run.add(trip_id)


def _arrives_before_leaving(times: Iterable[Times]) -> bool:
    last_departure = None
    for arrival, departure in times:
        if arrival is not None and last_departure is not None and arrival < last_departure:
            return True
        if departure is not None:
            last_departure = departure
    return False


def same_time_runs(times: Iterable[Times]) -> Iterator[tuple[int, int]]:
    previous_departure: int | None = None
    potentially_same = 0
    fully_specified_same = 0
    for arrival, departure in times:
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
