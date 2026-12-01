from __future__ import annotations

import datetime

import pytest

from fakefeed import FakeFeed
from gtfs_validator.context import Context
from gtfs_validator.rules import registry
from gtfs_validator.rules.runner import DependencyFailed

CTX = Context(date=datetime.date(2026, 12, 1), country_code="US")
CODE = "transfer_walking_speed_too_fast"


def stop(row, stop_id, lat=None, lon=None, location_type=0, parent=None):
    return {
        "_row_number": row,
        "stop_id": stop_id,
        "stop_name": stop_id,
        "stop_lat": lat,
        "stop_lon": lon,
        "location_type": location_type,
        "parent_station": parent,
    }


def transfer(row, from_stop, to_stop, transfer_type=0, min_transfer_time=None):
    return {
        "_row_number": row,
        "from_stop_id": from_stop,
        "to_stop_id": to_stop,
        "transfer_type": transfer_type,
        "min_transfer_time": min_transfer_time,
    }


STOPS = [
    stop(2, "A", 40.0, -73.0),
    stop(3, "B", 40.001, -73.0),
    stop(4, "C", 40.0005, -73.0007),
    stop(5, "P", 40.002, -73.001, location_type=1),
    stop(6, "CH", parent="P"),
    stop(7, "Z0", 0.0, 0.0),
]

WALK = [
    transfer(2, "A", "B", 2, 30),
    transfer(3, "A", "B", 0, 60),
    transfer(4, "A", "CH", 0, 0),
    transfer(5, "A", "NOSUCH", 0, 1),
    transfer(6, "A", "Z0", 1, 10),
    transfer(7, "B", "A", 0, None),
    transfer(8, "A", "A", 0, 0),
    transfer(9, "B", "C", None, 5),
    transfer(10, None, "B", None, None),
    transfer(11, "C", "A", 2, None),
    transfer(12, "C", "B", 0, None),
    transfer(13, "C", "CH", 3, 500),
    transfer(14, "B", "CH", 2, 0),
]

MEASURED_ON_WALK = [
    {
        "csvRowNumber": 2,
        "fromStopId": "A",
        "toStopId": "B",
        "minTransferTime": 30,
        "stopDistance": 111.19510117719409,
    },
    {
        "csvRowNumber": 4,
        "fromStopId": "A",
        "toStopId": "CH",
        "minTransferTime": 0,
        "stopDistance": 238.1446793692131,
    },
    {
        "csvRowNumber": 6,
        "fromStopId": "A",
        "toStopId": "Z0",
        "minTransferTime": 10,
        "stopDistance": 8568438.594310714,
    },
    {
        "csvRowNumber": 9,
        "fromStopId": "B",
        "toStopId": "C",
        "minTransferTime": 5,
        "stopDistance": 81.52485454298692,
    },
    {
        "csvRowNumber": 14,
        "fromStopId": "B",
        "toStopId": "CH",
        "minTransferTime": 0,
        "stopDistance": 140.07044825769188,
    },
]


def fire(tables, unindexable=frozenset()):
    registry.load_rules()
    feed = FakeFeed(tables, unindexable=unindexable)
    return [notice.context for notice in registry.FILE_REGISTRY[CODE].func(feed, CTX)]


def test_the_walk_probe_matches_the_jar_in_file_order_with_haversine_distances():
    assert fire({"stops.txt": STOPS, "transfers.txt": WALK}) == MEASURED_ON_WALK


def test_the_notice_carries_upstreams_field_order():
    got = fire({"stops.txt": STOPS, "transfers.txt": [WALK[0]]})
    assert list(got[0]) == [
        "csvRowNumber",
        "fromStopId",
        "toStopId",
        "minTransferTime",
        "stopDistance",
    ]


def test_a_transfer_slow_enough_to_walk_draws_nothing():
    assert fire({"stops.txt": STOPS, "transfers.txt": [transfer(2, "A", "B", 2, 60)]}) == []


def test_exactly_two_metres_per_second_is_not_too_fast_and_one_ulp_more_is():
    tables = {
        "stops.txt": [
            stop(2, "O", 0.0, 0.0),
            stop(3, "AT_20_M", 0.0, 0.00017986403886693732),
            stop(4, "PAST_20_M", 0.0, 0.00017986403886693738),
        ],
        "transfers.txt": [
            transfer(2, "O", "AT_20_M", 2, 10),
            transfer(3, "O", "PAST_20_M", 2, 10),
        ],
    }
    assert [(row["csvRowNumber"], row["stopDistance"]) for row in fire(tables)] == [
        (3, 20.000000000000004)
    ]


def test_an_unresolvable_stop_is_skipped_rather_than_measured_from_the_origin():
    tables = {"stops.txt": STOPS, "transfers.txt": [transfer(2, "A", "NOSUCH", 0, 1)]}
    assert fire(tables) == []


def test_a_stop_really_at_the_origin_is_measured():
    tables = {"stops.txt": STOPS, "transfers.txt": [transfer(2, "A", "Z0", 0, 10)]}
    assert [row["stopDistance"] for row in fire(tables)] == [8568438.594310714]


def test_a_transfer_without_min_transfer_time_is_skipped():
    tables = {"stops.txt": STOPS, "transfers.txt": [transfer(2, "A", "B", 0, None)]}
    assert fire(tables) == []


@pytest.mark.parametrize("column", ["from_stop_id", "to_stop_id", "min_transfer_time"])
def test_a_transfers_header_without_a_needed_column_skips_the_validator(column):
    row = transfer(2, "A", "B", 2, 30)
    del row[column]
    assert fire({"stops.txt": STOPS, "transfers.txt": [row]}) == []


def test_an_absent_transfers_file_draws_nothing():
    assert fire({"stops.txt": STOPS}) == []


@pytest.mark.parametrize("failed", ["transfers.txt", "stops.txt"])
def test_either_failed_table_silences_the_validator(failed):
    with pytest.raises(DependencyFailed):
        fire({"stops.txt": STOPS, "transfers.txt": WALK}, frozenset({failed}))
