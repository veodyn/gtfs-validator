from __future__ import annotations

import datetime

import pytest

from fakefeed import FakeFeed
from gtfs_validator.context import Context
from gtfs_validator.rules import registry
from gtfs_validator.rules.feedview import DependencyFailed

CTX = Context(date=datetime.date(2026, 6, 1), country_code="US")
STOPS_CODE = "stops_too_close"
STATIONS_CODE = "stations_too_close"
NON_PARENT_CODE = "stop_too_close_to_non_parent_station"


def stop(row, stop_id, lat, lon, location_type=None, parent=None, level=None):
    return {
        "_row_number": row,
        "stop_id": stop_id,
        "stop_lat": lat,
        "stop_lon": lon,
        "location_type": location_type,
        "parent_station": parent,
        "level_id": level,
    }


def level(row, level_id, index):
    return {"_row_number": row, "level_id": level_id, "level_index": index}


CLOSE_STOPS = [
    stop(2, "S1", 40.7, -74.0, 0, "ST1"),
    stop(3, "FAR1", 40.8, -74.0),
    stop(4, "S2", 40.70001, -74.0, 0),
    stop(5, "ST1", 40.700005, -74.0, 1),
    stop(6, "ST2", 40.700005, -74.000005, 1),
    stop(7, "D1", 41.0, -73.0),
    stop(8, "D2", 41.0, -73.0),
    stop(9, "D3", 41.0, -73.0),
    stop(12, "B1", 41.1, -73.1),
    stop(13, "B2", 41.1000179, -73.1),
    stop(14, "B3", 41.2, -73.2),
    stop(15, "B4", 41.2000181, -73.2),
    stop(16, "E1", 41.3, -73.3),
    stop(17, "E2", 41.3, -73.3, 2, "ST9"),
    stop(19, "O1", 0.5, 0.5),
    stop(20, "O2", 0.5, 0.5),
    stop(21, "P1", 89.5, 10.0),
    stop(22, "P2", 89.5, 10.0),
    stop(23, "FAR2", 40.800008, -74.0),
    stop(24, "X1", -33.8688, 151.2093),
    stop(25, "X2", -33.8688, 151.209301, 1),
    stop(26, "Y1", 51.5, 179.9999999),
    stop(27, "Y2", 51.5, -179.9999999),
    stop(28, "G1", 1.5, 0.0),
    stop(29, "G2", 1.5000001, 0.0),
    stop(30, "NOLON", 41.0, None),
]


def fire(code, tables, unindexable=frozenset()):
    registry.load_rules()
    feed = FakeFeed(tables, unindexable=unindexable)
    return [notice.context for notice in registry.FILE_REGISTRY[code].func(feed, CTX)]


def pair(first, second):
    return {
        "csvRowNumber1": first["_row_number"],
        "stopId1": first["stop_id"],
        "stopLat1": first["stop_lat"],
        "stopLon1": first["stop_lon"],
        "csvRowNumber2": second["_row_number"],
        "stopId2": second["stop_id"],
        "stopLat2": second["stop_lat"],
        "stopLon2": second["stop_lon"],
    }


def by_id(rows):
    return {row["stop_id"]: row for row in rows}


def test_stops_under_two_metres_pair_in_file_order_of_first_then_second():
    rows = by_id(CLOSE_STOPS)
    expected = [
        ("S1", "S2"),
        ("FAR1", "FAR2"),
        ("D1", "D2"),
        ("D1", "D3"),
        ("D2", "D3"),
        ("B1", "B2"),
        ("Y1", "Y2"),
        ("G1", "G2"),
    ]
    assert fire(STOPS_CODE, {"stops.txt": CLOSE_STOPS}) == [
        pair(rows[first], rows[second]) for first, second in expected
    ]


def test_two_stations_under_two_metres_are_reported_once():
    rows = by_id(CLOSE_STOPS)
    assert fire(STATIONS_CODE, {"stops.txt": CLOSE_STOPS}) == [pair(rows["ST1"], rows["ST2"])]


def test_a_stop_near_a_station_other_than_its_parent_names_the_stop_first():
    assert fire(NON_PARENT_CODE, {"stops.txt": CLOSE_STOPS}) == [
        {
            "stopCsvRowNumber": 2, "stopId": "S1", "stopLat": 40.7, "stopLon": -74.0,
            "stationCsvRowNumber": 6, "stationId": "ST2", "stationLat": 40.700005,
            "stationLon": -74.000005,
        },
        {
            "stopCsvRowNumber": 4, "stopId": "S2", "stopLat": 40.70001, "stopLon": -74.0,
            "stationCsvRowNumber": 5, "stationId": "ST1", "stationLat": 40.700005,
            "stationLon": -74.0,
        },
        {
            "stopCsvRowNumber": 4, "stopId": "S2", "stopLat": 40.70001, "stopLon": -74.0,
            "stationCsvRowNumber": 6, "stationId": "ST2", "stationLat": 40.700005,
            "stationLon": -74.000005,
        },
        {
            "stopCsvRowNumber": 24, "stopId": "X1", "stopLat": -33.8688, "stopLon": 151.2093,
            "stationCsvRowNumber": 25, "stationId": "X2", "stationLat": -33.8688,
            "stationLon": 151.209301,
        },
    ]


def test_well_separated_stops_and_a_child_beside_its_parent_report_nothing():
    rows = [
        stop(2, "Q1", 47.0, -78.0, 0, "QS"),
        stop(3, "QS", 47.0000001, -78.0, 1),
        stop(4, "Q2", 47.00003, -78.0, 0),
    ]
    for code in (STOPS_CODE, STATIONS_CODE, NON_PARENT_CODE):
        assert fire(code, {"stops.txt": rows}) == []


LEVELLED = [
    stop(3, "L0A", 43.1, -71.0, 0, "LST", "L0"),
    stop(4, "L1A", 43.1, -71.0, 0, "LST", "L1"),
    stop(5, "L0B", 43.1, -71.0, 0, "LST", "L0b"),
    stop(6, "N0", 43.2, -71.0, 0, None, "L0"),
    stop(7, "N1", 43.2, -71.0, 0, None, "L1"),
    stop(8, "NM1", 43.2, -71.0, 0, None, "Lm1"),
    stop(9, "N1B", 43.2, -71.0, 0, None, "L1"),
    stop(10, "H1", 43.3, -71.0, 0, None, "Lh"),
    stop(11, "H2", 43.3, -71.0, 0, None, "Lh2"),
    stop(12, "U1", 43.4, -71.0, 0, None, "L1"),
    stop(13, "U2", 43.4, -71.0, 0, None, "NOPE"),
    stop(14, "V1", 43.5, -71.0, 0, None, "L1"),
    stop(15, "V2", 43.5, -71.0, 0),
    stop(16, "W1", 43.6, -71.0, 1, None, "L1"),
    stop(17, "W2", 43.6, -71.0, 1, None, "Lm1"),
]
LEVELS = [
    level(2, "L0", 0.0),
    level(3, "L1", 1.0),
    level(4, "Lm1", -1.0),
    level(5, "L0b", 0.0),
    level(6, "Lh", 0.5),
    level(7, "Lh2", 1.5),
]


def test_levels_separate_siblings_on_different_floors_and_strangers_across_ground():
    rows = by_id(LEVELLED)
    expected = [("L0A", "L0B"), ("N1", "N1B"), ("H1", "H2"), ("U1", "U2"), ("V1", "V2")]
    assert fire(STOPS_CODE, {"stops.txt": LEVELLED, "levels.txt": LEVELS}) == [
        pair(rows[first], rows[second]) for first, second in expected
    ]
    assert fire(STATIONS_CODE, {"stops.txt": LEVELLED, "levels.txt": LEVELS}) == []


def test_without_levels_txt_every_floor_counts_as_the_same_place():
    reported = fire(STOPS_CODE, {"stops.txt": LEVELLED})
    assert len(reported) == 3 + 6 + 1 + 1 + 1


def test_a_failed_levels_table_skips_every_code():
    tables = {"stops.txt": CLOSE_STOPS, "levels.txt": LEVELS}
    for code in (STOPS_CODE, STATIONS_CODE, NON_PARENT_CODE):
        with pytest.raises(DependencyFailed):
            fire(code, tables, unindexable=frozenset({"levels.txt"}))


def test_a_cluster_reports_every_pair_without_a_result_limit():
    cluster = [stop(n + 2, f"C{n}", 41.0, -73.0) for n in range(40)]
    reported = fire(STOPS_CODE, {"stops.txt": cluster})
    assert len(reported) == 40 * 39 // 2
    assert [(n["csvRowNumber1"], n["csvRowNumber2"]) for n in reported] == sorted(
        (first, second) for first in range(2, 42) for second in range(first + 1, 42)
    )
