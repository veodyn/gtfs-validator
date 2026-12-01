from __future__ import annotations

import datetime

import pytest

from fakefeed import FakeFeed
from gtfs_validator.context import Context
from gtfs_validator.manifest import load_manifest
from gtfs_validator.rules import registry
from gtfs_validator.rules.runner import DependencyFailed

CODE = "duplicate_trips"
CTX = Context(date=datetime.date(2026, 6, 1), country_code="US")


def trip(number, trip_id, service_id="WEEK"):
    return {"_row_number": number, "trip_id": trip_id, "route_id": "R1", "service_id": service_id}


def stop_times(first_row, trip_id, stops, start=8 * 3600, sequences=None):
    return [
        {
            "_row_number": first_row + index,
            "trip_id": trip_id,
            "stop_id": stop_id,
            "stop_sequence": sequences[index] if sequences else index + 1,
            "arrival_time": start + index * 300,
            "departure_time": start + index * 300,
        }
        for index, stop_id in enumerate(stops)
    ]


def fire(trips, times, unindexable=frozenset()):
    registry.load_rules()
    view = FakeFeed({"trips.txt": trips, "stop_times.txt": times}, unindexable)
    return [notice.context for notice in registry.FILE_REGISTRY[CODE].func(view, CTX)]


def test_two_trips_with_the_same_service_stops_and_times_are_reported():
    got = fire(
        [trip(2, "T1"), trip(3, "T2")],
        [*stop_times(2, "T1", ["A", "B"]), *stop_times(4, "T2", ["A", "B"])],
    )
    assert got == [
        {
            "tripId1": "T1",
            "tripId2": "T2",
            "csvRowNumberTripId1FirstStopTime": 2,
            "csvRowNumberTripId2FirstStopTime": 4,
        }
    ]


def test_the_context_keys_are_in_the_order_upstream_declares_them():
    got = fire(
        [trip(2, "T1"), trip(3, "T2")],
        [*stop_times(2, "T1", ["A", "B"]), *stop_times(4, "T2", ["A", "B"])],
    )
    assert list(got[0]) == list(load_manifest().context_fields_of(CODE))


def test_trips_differing_in_service_stops_or_times_are_not_reported():
    trips = [trip(2, "T1"), trip(3, "T2", "SAT"), trip(4, "T3"), trip(5, "T4")]
    times = [
        *stop_times(2, "T1", ["A", "B"]),
        *stop_times(4, "T2", ["A", "B"]),
        *stop_times(6, "T3", ["A", "C"]),
        *stop_times(8, "T4", ["A", "B"], start=9 * 3600),
    ]
    assert fire(trips, times) == []


def test_every_later_duplicate_names_the_first_trip_in_trips_txt_order():
    trips = [trip(2, "T1"), trip(3, "T2"), trip(4, "T3")]
    times = [
        *stop_times(2, "T3", ["A", "B"]),
        *stop_times(4, "T1", ["A", "B"]),
        *stop_times(6, "T2", ["A", "B"]),
    ]
    got = fire(trips, times)
    assert [(row["tripId1"], row["tripId2"]) for row in got] == [("T1", "T2"), ("T1", "T3")]


def test_stops_are_compared_by_position_in_sequence_order_not_by_sequence_value():
    shuffled = stop_times(4, "T2", ["A", "B", "C"], sequences=[10, 20, 30])
    times = [*stop_times(2, "T1", ["A", "B", "C"]), shuffled[2], shuffled[0], shuffled[1]]
    got = fire([trip(2, "T1"), trip(3, "T2")], times)
    assert got[0]["csvRowNumberTripId2FirstStopTime"] == 4


def test_absent_times_compare_equal_to_each_other():
    first = stop_times(2, "T1", ["A", "B", "C"])
    second = stop_times(5, "T2", ["A", "B", "C"])
    for row in (first[1], second[1]):
        row["arrival_time"] = None
        row["departure_time"] = None
    got = fire([trip(2, "T1"), trip(3, "T2")], [*first, *second])
    assert [(row["tripId1"], row["tripId2"]) for row in got] == [("T1", "T2")]


def test_a_trip_with_a_stop_time_lacking_stop_id_is_skipped():
    first = stop_times(2, "T1", ["A", "B"])
    second = stop_times(4, "T2", ["A", "B"])
    first[1]["stop_id"] = None
    second[1]["stop_id"] = None
    assert fire([trip(2, "T1"), trip(3, "T2")], [*first, *second]) == []


def test_a_trip_without_stop_times_is_skipped():
    assert fire([trip(2, "T1"), trip(3, "T2")], []) == []


@pytest.mark.parametrize("failed", ["trips.txt", "stop_times.txt"])
def test_a_failed_dependency_silences_the_rule(failed):
    with pytest.raises(DependencyFailed):
        fire(
            [trip(2, "T1"), trip(3, "T2")],
            [*stop_times(2, "T1", ["A"]), *stop_times(3, "T2", ["A"])],
            frozenset({failed}),
        )


def test_a_fingerprint_collision_never_reports_trips_that_differ(monkeypatch):
    from gtfs_validator.rules import duplicate_trips

    monkeypatch.setattr(duplicate_trips, "_fingerprint", lambda pattern: 0)
    trips = [trip(2, "T1"), trip(3, "T2"), trip(4, "T3")]
    times = [
        *stop_times(2, "T1", ["A", "B"]),
        *stop_times(4, "T2", ["A", "C"]),
        *stop_times(6, "T3", ["A", "C"]),
    ]
    got = fire(trips, times)
    assert [(row["tripId1"], row["tripId2"]) for row in got] == [("T2", "T3")]
