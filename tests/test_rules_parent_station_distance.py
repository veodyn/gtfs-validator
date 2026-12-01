from __future__ import annotations

import datetime

import pytest

from fakefeed import FakeFeed
from gtfs_validator.context import Context
from gtfs_validator.rules import registry
from gtfs_validator.rules.feedview import DependencyFailed

CTX = Context(date=datetime.date(2026, 6, 1), country_code="US")
FAR_CODE = "child_stop_far_from_parent_station"
TOO_FAR_CODE = "child_stop_too_far_from_parent_station"


def stop(row, stop_id, lat, lon, location_type=None, parent=None):
    return {
        "_row_number": row,
        "stop_id": stop_id,
        "stop_lat": lat,
        "stop_lon": lon,
        "location_type": location_type,
        "parent_station": parent,
    }


STOPS = [
    stop(2, "C1", 42.01, -75.0, 0, "ST4"),
    stop(3, "ST4", 42.0, -75.0, 1),
    stop(4, "C2", 42.2, -75.0, 0, "ST4"),
    stop(5, "C3", 42.005, -75.0, 0, "ST4"),
    stop(6, "C4", 42.3, -75.0, 2, "ST4"),
    stop(7, "C5", 0.5, 0.5, 0, "ST4"),
    stop(8, "ST5", 0.2, 0.2, 1),
    stop(9, "C6", 42.0, -75.0, 0, "ST5"),
    stop(10, "C7", 42.0, -75.0, 0, "C1"),
    stop(11, "C8", 42.009, -75.0, 0, "ST4"),
    stop(12, "C9", 42.0899, -75.0, 0, "ST4"),
    stop(13, "C10", 42.5, -75.0, None, "ST4"),
    stop(14, "C11", 42.5, -75.0, 0, "MISSING"),
    stop(15, "C12", 42.5, None, 0, "ST4"),
]


def fire(code, rows, unindexable=frozenset()):
    registry.load_rules()
    feed = FakeFeed({"stops.txt": rows}, unindexable=unindexable)
    return [notice.context for notice in registry.FILE_REGISTRY[code].func(feed, CTX)]


def far(child, lat, distance):
    return {
        "childStopId": child,
        "childStopLat": lat,
        "childStopLon": -75.0,
        "parentStationId": "ST4",
        "parentStationLat": 42.0,
        "parentStationLon": -75.0,
        "distance": distance,
    }


def test_a_child_over_a_kilometre_away_is_far_in_file_order_with_the_jar_distances():
    assert fire(FAR_CODE, STOPS) == [
        far("C1", 42.01, 1111.9510117747702),
        far("C8", 42.009, 1000.7559105975761),
        far("C9", 42.0899, 9996.439595855778),
    ]


def test_a_child_over_ten_kilometres_away_is_too_far_and_not_also_far():
    assert fire(TOO_FAR_CODE, STOPS) == [
        far("C2", 42.2, 22239.020235496817),
        far("C10", 42.5, 55597.550588742044),
    ]


def test_children_within_a_kilometre_report_nothing():
    rows = [stop(2, "ST", 42.0, -75.0, 1), stop(3, "NEAR", 42.005, -75.0, 0, "ST")]
    assert fire(FAR_CODE, rows) == []
    assert fire(TOO_FAR_CODE, rows) == []


def test_a_failed_stops_table_skips_the_rule():
    with pytest.raises(DependencyFailed):
        fire(FAR_CODE, STOPS, unindexable=frozenset({"stops.txt"}))
