from __future__ import annotations

import datetime

import pytest

from fakefeed import FakeFeed
from gtfs_validator.context import Context
from gtfs_validator.rules import registry

CODE = "missing_required_field"
CTX = Context(date=datetime.date(2026, 6, 1), country_code="US")
ALLOWED, NOT_AVAILABLE, MUST_PHONE, ON_REQUEST = 0, 1, 2, 3
UNRECOGNIZED = 5


def route(route_id, pickup=None, drop_off=None):
    return {
        "_row_number": 2,
        "route_id": route_id,
        "continuous_pickup": pickup,
        "continuous_drop_off": drop_off,
    }


def trip(number, trip_id, route_id="R1", shape_id=None):
    return {
        "_row_number": number,
        "trip_id": trip_id,
        "route_id": route_id,
        "service_id": "WEEK",
        "shape_id": shape_id,
    }


def stop_time(trip_id, sequence, pickup=None, drop_off=None):
    return {
        "_row_number": 2,
        "trip_id": trip_id,
        "stop_id": f"S{sequence}",
        "stop_sequence": sequence,
        "continuous_pickup": pickup,
        "continuous_drop_off": drop_off,
    }


def plain_stop_time(trip_id, sequence):
    return {"_row_number": 2, "trip_id": trip_id, "stop_id": "S", "stop_sequence": sequence}


def fire(routes, trips, times, unindexable=frozenset()):
    registry.load_rules()
    view = FakeFeed(
        {"routes.txt": routes, "trips.txt": trips, "stop_times.txt": times}, unindexable
    )
    return [
        (notice.context["csvRowNumber"], notice.context["fieldName"])
        for notice in registry.FILE_REGISTRY[CODE].func(view, CTX)
        if notice.context["filename"] == "trips.txt"
    ]


@pytest.mark.parametrize("value", [ALLOWED, MUST_PHONE, ON_REQUEST])
def test_a_shapeless_trip_on_a_continuous_route_is_reported(value):
    got = fire([route("R1", pickup=value)], [trip(2, "T1")], [stop_time("T1", 1)])
    assert got == [(2, "shape_id")]


@pytest.mark.parametrize("value", [None, NOT_AVAILABLE, UNRECOGNIZED])
def test_a_route_without_continuous_stopping_is_not_reported(value):
    assert fire([route("R1", drop_off=value)], [trip(2, "T1")], [stop_time("T1", 1)]) == []


def test_a_trip_with_a_shape_is_not_reported():
    got = fire([route("R1", pickup=ALLOWED)], [trip(2, "T1", shape_id="SH")], [stop_time("T1", 1)])
    assert got == []


def test_a_stop_time_value_overrides_the_route():
    times = [stop_time("T1", 1, NOT_AVAILABLE, NOT_AVAILABLE), stop_time("T1", 2, 1, 1)]
    assert fire([route("R1", pickup=ALLOWED, drop_off=ALLOWED)], [trip(2, "T1")], times) == []


def test_a_stop_time_without_a_value_falls_back_to_the_route():
    times = [stop_time("T1", 1, NOT_AVAILABLE, NOT_AVAILABLE), stop_time("T1", 2, None, 1)]
    got = fire([route("R1", pickup=MUST_PHONE)], [trip(2, "T1")], times)
    assert got == [(2, "shape_id")]


def test_one_continuous_stop_time_is_enough():
    times = [stop_time("T1", 1), stop_time("T1", 2, drop_off=ON_REQUEST)]
    assert fire([route("R1")], [trip(2, "T1")], times) == [(2, "shape_id")]


def test_a_trip_without_stop_times_uses_the_route():
    got = fire([route("R1", drop_off=ALLOWED)], [trip(2, "T1"), trip(3, "T2")], [])
    assert got == [(2, "shape_id"), (3, "shape_id")]


def test_a_trip_on_an_unknown_route_is_not_continuous():
    got = fire([route("R1", pickup=ALLOWED)], [trip(2, "T1", route_id="R9")], [])
    assert got == []


def test_trips_are_reported_in_trips_txt_order():
    trips = [trip(4, "T3"), trip(2, "T1"), trip(3, "T2")]
    times = [stop_time("T1", 1), stop_time("T2", 1), stop_time("T3", 1)]
    got = fire([route("R1", pickup=ALLOWED)], trips, times)
    assert [row for row, _ in got] == [4, 2, 3]


def test_nothing_runs_when_no_table_declares_a_continuous_column():
    routes = [{"_row_number": 2, "route_id": "R1"}]
    assert fire(routes, [trip(2, "T1")], [plain_stop_time("T1", 1)]) == []


def test_a_stop_times_column_alone_is_enough_to_run():
    routes = [{"_row_number": 2, "route_id": "R1"}]
    times = [stop_time("T1", 1, pickup=ALLOWED)]
    assert fire(routes, [trip(2, "T1")], times) == [(2, "shape_id")]


def test_sources_follow_upstream_validator_class_name_order():
    registry.load_rules()
    view = FakeFeed(
        {
            "routes.txt": [route("R1", pickup=ALLOWED)],
            "trips.txt": [trip(2, "T1")],
            "stop_times.txt": [stop_time("T1", 1)],
            "stops.txt": [{"_row_number": 2, "stop_id": "S1"}],
            "transfers.txt": [
                {"_row_number": 2, "from_stop_id": "S1", "to_stop_id": "S1", "transfer_type": 4}
            ],
            "fare_leg_join_rules.txt": [
                {"_row_number": 2, "from_network_id": "N1", "from_stop_id": "S1"}
            ],
        }
    )
    got = [notice.context["filename"] for notice in registry.FILE_REGISTRY[CODE].func(view, CTX)]
    assert got == ["fare_leg_join_rules.txt", "transfers.txt", "transfers.txt", "trips.txt"]


@pytest.mark.parametrize("failed", ["routes.txt", "trips.txt"])
def test_a_failed_dependency_silences_only_this_source(failed):
    got = fire(
        [route("R1", pickup=ALLOWED)],
        [trip(2, "T1")],
        [stop_time("T1", 1)],
        frozenset({failed}),
    )
    assert got == []
