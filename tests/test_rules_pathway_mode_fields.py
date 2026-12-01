from __future__ import annotations

import datetime

from fakefeed import FakeFeed
from gtfs_validator.context import Context
from gtfs_validator.rules import registry

CTX = Context(date=datetime.date(2026, 6, 1), country_code="US")
SLOPE_CODE = "irrelevant_max_slope_set_for_pathway_mode"
RECOMMENDED_CODE = "missing_recommended_field"


def pathway(row, pathway_id, mode, length=None, traversal_time=None, stairs=None, slope=None):
    return {
        "_row_number": row,
        "pathway_id": pathway_id,
        "from_stop_id": "PA",
        "to_stop_id": "PB",
        "pathway_mode": mode,
        "is_bidirectional": 1,
        "length": length,
        "traversal_time": traversal_time,
        "stair_count": stairs,
        "max_slope": slope,
    }


PATHWAYS = [
    pathway(2, "W1", 1, slope=0.1),
    pathway(3, "W2", 1, length=10.0),
    pathway(4, "ST1", 2, length=10.0, traversal_time=5, slope=0.2),
    pathway(5, "ST2", 2, stairs=3),
    pathway(6, "MS1", 3, slope=0.3),
    pathway(7, "ES1", 4, slope=0.0),
    pathway(8, "ES2", 4, slope=-0.5),
    pathway(9, "EL1", 5, slope=1.0),
    pathway(10, "FG1", 6, slope=0.05),
    pathway(11, "XG1", 7, slope=0.0),
    pathway(12, "XG2", 7, slope=-0.0),
    pathway(13, "UN1", 9, slope=0.4),
    pathway(14, "EL2", 5, traversal_time=12),
]


def slope_notices(rows):
    registry.load_rules()
    spec = registry.REGISTRY[SLOPE_CODE]
    return [notice.context for row in rows for notice in spec.func(row, CTX)]


def recommended_notices(tables, unindexable=frozenset()):
    registry.load_rules()
    feed = FakeFeed(tables, unindexable=unindexable)
    return [
        notice.context
        for notice in registry.FILE_REGISTRY[RECOMMENDED_CODE].func(feed, CTX)
        if notice.context["filename"] == "pathways.txt"
    ]


def test_a_non_zero_slope_on_a_mode_without_a_slope_is_reported_with_the_mode_number():
    assert slope_notices(PATHWAYS) == [
        {"csvRowNumber": 4, "pathwayId": "ST1", "pathwayMode": 2, "maxSlope": 0.2},
        {"csvRowNumber": 8, "pathwayId": "ES2", "pathwayMode": 4, "maxSlope": -0.5},
        {"csvRowNumber": 9, "pathwayId": "EL1", "pathwayMode": 5, "maxSlope": 1.0},
        {"csvRowNumber": 10, "pathwayId": "FG1", "pathwayMode": 6, "maxSlope": 0.05},
    ]


def test_walkways_moving_sidewalks_zero_slopes_and_unknown_modes_are_not_reported():
    rows = [PATHWAYS[0], PATHWAYS[4], PATHWAYS[5], PATHWAYS[9], PATHWAYS[10], PATHWAYS[11]]
    assert slope_notices(rows) == []


def recommended(row, field):
    return {"filename": "pathways.txt", "csvRowNumber": row, "fieldName": field}


def test_each_mode_wants_its_own_fields_in_row_order():
    assert recommended_notices({"pathways.txt": PATHWAYS}) == [
        recommended(2, "length"),
        recommended(4, "stair_count"),
        recommended(6, "traversal_time"),
        recommended(7, "traversal_time"),
        recommended(8, "traversal_time"),
        recommended(9, "traversal_time"),
        recommended(10, "length"),
        recommended(11, "length"),
        recommended(12, "length"),
    ]


def test_a_pathway_missing_every_field_reports_only_the_one_its_mode_recommends():
    rows = [pathway(2, "S", 2), pathway(3, "W", 1), pathway(4, "E", 5)]
    assert recommended_notices({"pathways.txt": rows}) == [
        recommended(2, "stair_count"),
        recommended(3, "length"),
        recommended(4, "traversal_time"),
    ]


def test_complete_pathways_report_nothing():
    rows = [
        pathway(2, "W", 1, length=5.0),
        pathway(3, "S", 2, stairs=10),
        pathway(4, "E", 5, traversal_time=30),
    ]
    assert recommended_notices({"pathways.txt": rows}) == []


def test_a_failed_pathways_table_still_reports_its_surviving_rows():
    reported = recommended_notices(
        {"pathways.txt": [pathway(2, "W", 1)]}, unindexable=frozenset({"pathways.txt"})
    )
    assert reported == [recommended(2, "length")]
