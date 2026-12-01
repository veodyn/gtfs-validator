from __future__ import annotations

from collections.abc import Iterator

from gtfs_validator.context import Context
from gtfs_validator.notices import Notice, Severity
from gtfs_validator.rules._shared import stop_time_trips
from gtfs_validator.rules.registry import file_rule

CODE = "duplicate_trips"
TRIPS = "trips.txt"
STOP_ID = "stop_id"
ARRIVAL = "arrival_time"
DEPARTURE = "departure_time"
ABSENT_TIME = -1

StopPattern = tuple[tuple[str, int, int], ...]
TripRef = tuple[str, int]


@file_rule(code=CODE, severity=Severity.WARNING)
def check(feed, ctx: Context) -> Iterator[Notice]:
    trips = feed.rows(TRIPS)
    fingerprints = _fingerprints_by_trip(feed)
    buckets: dict[tuple[object, int], list[TripRef]] = {}
    for trip in trips:
        trip_id = trip.get("trip_id")
        known = fingerprints.get(trip_id)
        if known is None:
            continue
        fingerprint, first_row = known
        bucket = buckets.setdefault((trip.get("service_id"), fingerprint), [])
        original = _first_identical(feed, trip_id, bucket)
        if original is None:
            bucket.append((trip_id, first_row))
            continue
        yield Notice(
            CODE,
            Severity.WARNING,
            {
                "tripId1": original[0],
                "tripId2": trip_id,
                "csvRowNumberTripId1FirstStopTime": original[1],
                "csvRowNumberTripId2FirstStopTime": first_row,
            },
        )


def _fingerprints_by_trip(feed) -> dict[str, tuple[int, int]]:
    fingerprints: dict[str, tuple[int, int]] = {}
    for trip_id, rows in stop_time_trips.stream_trips(feed):
        pattern = _pattern(rows)
        if pattern is not None:
            fingerprints[trip_id] = (_fingerprint(pattern), rows[0]["_row_number"])
    return fingerprints


def _first_identical(feed, trip_id: str, bucket: list[TripRef]) -> TripRef | None:
    if not bucket:
        return None
    pattern = _pattern(stop_time_trips.rows_for_trip(feed, trip_id))
    for candidate in bucket:
        if _pattern(stop_time_trips.rows_for_trip(feed, candidate[0])) == pattern:
            return candidate
    return None


def _pattern(rows: list[dict]) -> StopPattern | None:
    if not rows or any(row.get(STOP_ID) is None for row in rows):
        return None
    return tuple(
        (row[STOP_ID], _seconds(row.get(ARRIVAL)), _seconds(row.get(DEPARTURE))) for row in rows
    )


def _seconds(value: int | None) -> int:
    return ABSENT_TIME if value is None else value


def _fingerprint(pattern: StopPattern) -> int:
    return hash(pattern)
