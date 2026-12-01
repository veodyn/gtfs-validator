from __future__ import annotations

import datetime

from fakefeed import FakeFeed
from gtfs_validator.context import Context
from gtfs_validator.rules import registry

CTX = Context(date=datetime.date(2026, 7, 25), country_code="US")


def fire(tables):
    registry.load_rules()
    return [
        n.context
        for n in registry.FILE_REGISTRY["duplicate_geography_id"].func(FakeFeed(tables), CTX)
    ]


def sorted_rows(rows):
    return sorted(rows, key=lambda row: sorted(row.items()))


def test_one_id_in_two_files_is_reported_with_both_positions():
    tables = {
        "stops.txt": [
            {"_row_number": 4, "stop_id": "SHARED_GRP"},
            {"_row_number": 5, "stop_id": "SHARED_GEO"},
            {"_row_number": 6, "stop_id": "S1"},
        ],
        "location_groups.txt": [{"_row_number": 2, "location_group_id": "SHARED_GRP"}],
        "locations.geojson": [
            {
                "_row_number": 0,
                "feature_id": "SHARED_GEO",
                "feature_index": 0,
                "geometry_type": "Polygon",
            }
        ],
    }
    assert sorted_rows(fire(tables)) == sorted_rows(
        [
            {"geographyId": "SHARED_GEO", "csvRowNumberA": 5, "featureIndex": 0},
            {"geographyId": "SHARED_GRP", "csvRowNumberA": 4, "csvRowNumberB": 2},
        ]
    )


def test_an_id_repeated_within_one_file_is_not_this_notice():
    tables = {
        "stops.txt": [
            {"_row_number": 2, "stop_id": "TWICE"},
            {"_row_number": 3, "stop_id": "TWICE"},
        ],
    }
    assert fire(tables) == []
