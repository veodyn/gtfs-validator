from __future__ import annotations

import datetime

import pytest

from fakefeed import FakeFeed
from gtfs_validator.context import Context
from gtfs_validator.rules import registry

CTX = Context(date=datetime.date(2026, 7, 27), country_code="US")


def stop(row_number, stop_id, level_id=None):
    return {"_row_number": row_number, "stop_id": stop_id, "stop_name": "N", "level_id": level_id}


def elevator(from_stop_id, to_stop_id):
    return {"from_stop_id": from_stop_id, "to_stop_id": to_stop_id, "pathway_mode": 5}


def reported(stops, elevators):
    registry.load_rules()
    feed = FakeFeed({"stops.txt": stops, "pathways.txt": elevators})
    return [
        (notice.context["stopId"], notice.context["csvRowNumber"])
        for notice in registry.FILE_REGISTRY["missing_level_id"].func(feed, CTX)
    ]


def test_endpoints_are_reported_in_java_hash_set_order_rather_than_stops_order():
    stops = [stop(2, "C"), stop(3, "A"), stop(4, "B")]
    elevators = [elevator("B", "C"), elevator("A", "B")]
    assert reported(stops, elevators) == [("A", 3), ("B", 4), ("C", 2)]


def test_colliding_endpoints_keep_the_order_the_pathways_name_them():
    stops = [stop(2, "Aa"), stop(3, "BB")]
    assert reported(stops, [elevator("BB", "Aa")]) == [("BB", 3), ("Aa", 2)]


@pytest.mark.parametrize(
    ("stops", "expected"),
    [
        ([stop(2, "S1"), stop(3, "S1")], [("S1", 2)]),
        ([stop(2, "S1"), stop(3, "S1", "L1")], [("S1", 2)]),
        ([stop(2, "S1", "L1"), stop(3, "S1")], []),
    ],
)
def test_only_the_first_stop_carrying_a_repeated_id_is_judged(stops, expected):
    assert reported(stops, [elevator("S1", "S1")]) == expected


def test_a_blank_endpoint_resolves_to_the_stop_whose_id_is_blank():
    assert reported([stop(2, "")], [elevator("", "GONE")]) == [("", 2)]
