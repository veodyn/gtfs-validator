from __future__ import annotations

import datetime

from fakefeed import FakeFeed
from gtfs_validator.context import Context
from gtfs_validator.rules import registry

CODE = "missing_recommended_file"
CTX = Context(date=datetime.date(2026, 6, 1), country_code="US")
SHAPE_POINT = {"_row_number": 2, "shape_id": "SH1", "shape_pt_sequence": 1}


def fixed_stop(trip_id="T1"):
    return {"_row_number": 2, "trip_id": trip_id, "stop_id": "S1", "stop_sequence": 1}


def zone_stop(trip_id="T2"):
    return {"_row_number": 3, "trip_id": trip_id, "location_id": "Z1", "stop_sequence": 1}


def group_stop(trip_id="T2"):
    return {"_row_number": 3, "trip_id": trip_id, "location_group_id": "G1", "stop_sequence": 1}


def fire(tables, unindexable=frozenset()):
    registry.load_rules()
    view = FakeFeed(tables, unindexable)
    return [notice.context for notice in registry.FILE_REGISTRY[CODE].func(view, CTX)]


def test_an_absent_shapes_txt_is_reported():
    assert fire({"stop_times.txt": [fixed_stop()]}) == [{"filename": "shapes.txt"}]


def test_a_shapes_txt_with_no_rows_is_reported():
    assert fire({"stop_times.txt": [fixed_stop()], "shapes.txt": []}) == [
        {"filename": "shapes.txt"}
    ]


def test_a_shapes_txt_with_rows_is_not_reported():
    assert fire({"stop_times.txt": [fixed_stop()], "shapes.txt": [SHAPE_POINT]}) == []


def test_zone_based_demand_responsive_service_is_exempt():
    assert fire({"stop_times.txt": [fixed_stop(), zone_stop()]}) == []


def test_fixed_stops_demand_responsive_service_is_exempt():
    tables = {
        "stop_times.txt": [fixed_stop(), group_stop()],
        "location_groups.txt": [{"_row_number": 2, "location_group_id": "G1"}],
    }
    assert fire(tables) == []


def test_a_location_group_stop_time_without_location_groups_rows_is_not_exempt():
    tables = {"stop_times.txt": [fixed_stop(), group_stop()], "location_groups.txt": []}
    assert fire(tables) == [{"filename": "shapes.txt"}]


def test_a_stop_time_naming_both_a_stop_and_a_zone_is_not_exempt():
    both = {**zone_stop(), "stop_id": "S1"}
    assert fire({"stop_times.txt": [both]}) == [{"filename": "shapes.txt"}]


def test_any_failed_table_silences_the_rule():
    assert fire({"stop_times.txt": [fixed_stop()]}, frozenset({"calendar.txt"})) == []
