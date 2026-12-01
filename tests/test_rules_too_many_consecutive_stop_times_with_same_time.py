from __future__ import annotations

import datetime

import pytest

from fakefeed import FakeFeed
from gtfs_validator.context import Context
from gtfs_validator.javahash import multimap_order
from gtfs_validator.manifest import load_manifest
from gtfs_validator.rules import registry
from gtfs_validator.rules.runner import DependencyFailed

CODE = "too_many_consecutive_stop_times_with_same_time"
CTX = Context(date=datetime.date(2026, 6, 1), country_code="US")
EIGHT = 8 * 3600
NINE = 9 * 3600


def rows(trip_id, pattern, first_row=2):
    built = []
    for index, cell in enumerate(pattern):
        arrival, departure = cell if isinstance(cell, tuple) else (cell, cell)
        built.append(
            {
                "_row_number": first_row + index,
                "trip_id": trip_id,
                "stop_id": f"S{index}",
                "stop_sequence": index + 1,
                "arrival_time": arrival,
                "departure_time": departure,
            }
        )
    return built


def fire(times, unindexable=frozenset()):
    registry.load_rules()
    view = FakeFeed({"stop_times.txt": times}, unindexable)
    return [notice.context for notice in registry.FILE_REGISTRY[CODE].func(view, CTX)]


def test_six_consecutive_stop_times_at_one_time_are_reported():
    assert fire(rows("T1", [EIGHT] * 6)) == [{"tripId": "T1", "entityCount": 6, "time": "08:00:00"}]


def test_the_context_keys_are_in_the_order_upstream_declares_them():
    got = fire(rows("T1", [EIGHT] * 6))
    assert list(got[0]) == list(load_manifest().context_fields_of(CODE))


def test_five_consecutive_stop_times_at_one_time_are_not_reported():
    assert fire(rows("T1", [*[EIGHT] * 5, NINE])) == []


def test_rows_without_times_inside_a_run_count_toward_it():
    got = fire(rows("T1", [EIGHT, None, None, EIGHT, EIGHT, EIGHT]))
    assert got == [{"tripId": "T1", "entityCount": 6, "time": "08:00:00"}]


def test_rows_without_times_after_the_last_confirmed_row_do_not_count():
    got = fire(rows("T1", [*[EIGHT] * 6, None, None]))
    assert [row["entityCount"] for row in got] == [6]


def test_rows_without_times_before_the_first_timed_row_do_not_count():
    assert fire(rows("T1", [None, None, *[EIGHT] * 5])) == []


def test_a_row_whose_arrival_and_departure_differ_ends_the_run():
    got = fire(rows("T1", [EIGHT, EIGHT, EIGHT, (EIGHT, EIGHT + 60), *[EIGHT + 60] * 5]))
    assert got == [{"tripId": "T1", "entityCount": 6, "time": "08:01:00"}]


def test_each_run_of_one_trip_is_reported_separately():
    got = fire(rows("T1", [7 * 3600] * 3 + [EIGHT] * 6 + [NINE] * 6))
    assert [(row["entityCount"], row["time"]) for row in got] == [(6, "08:00:00"), (6, "09:00:00")]


def test_stop_times_are_walked_in_stop_sequence_order():
    shuffled = rows("T1", [EIGHT] * 6 + [NINE])
    for row, sequence in zip(shuffled, [1, 2, 3, 5, 6, 7, 4], strict=True):
        row["stop_sequence"] = sequence
    assert fire(shuffled) == []


def test_trips_come_out_in_the_multimap_order_of_their_ids():
    ids = [f"trip{index}" for index in range(20)]
    times = []
    for index, trip_id in enumerate(ids):
        times.extend(rows(trip_id, [EIGHT] * 6, first_row=2 + index * 6))
    got = fire(times)
    assert [row["tripId"] for row in got] == multimap_order(ids)


def test_a_failed_stop_times_silences_the_rule():
    with pytest.raises(DependencyFailed):
        fire(rows("T1", [EIGHT] * 6), frozenset({"stop_times.txt"}))
