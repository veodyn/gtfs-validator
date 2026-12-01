from __future__ import annotations

import datetime

import pytest

from fakefeed import FakeFeed
from gtfs_validator.context import Context
from gtfs_validator.rules import registry
from gtfs_validator.rules.feedview import DependencyFailed

CTX = Context(date=datetime.date(2026, 6, 1), country_code="US")
CODE = "parent_station_missing_timezone"

STOP, STATION, ENTRANCE, NODE, BOARDING_AREA = 0, 1, 2, 3, 4


def stop(row, stop_id, location_type, parent=None, timezone=None):
    return {
        "_row_number": row,
        "stop_id": stop_id,
        "location_type": location_type,
        "parent_station": parent,
        "stop_timezone": timezone,
    }


STOPS = [
    stop(13, "TZST", STATION),
    stop(14, "TZC", STOP, "TZST", "America/Chicago"),
    stop(15, "TZP", STOP, "TZST"),
    stop(16, "TZB", BOARDING_AREA, "TZP", "Europe/London"),
    stop(17, "TZST2", STATION, None, "America/New_York"),
    stop(18, "TZE", ENTRANCE, "TZST2", "America/Chicago"),
    stop(19, "TZN", NODE, "TZST", "UTC"),
    stop(20, "TZM", STOP, "MISSING", "UTC"),
    stop(21, "TZW", 7, "TZST", "UTC"),
    stop(22, "TZS", STATION, "TZST", "UTC"),
    stop(24, "TZF", STOP, "TZST", "+01:00"),
]


def fire(rows, unindexable=frozenset()):
    registry.load_rules()
    feed = FakeFeed({"stops.txt": rows}, unindexable=unindexable)
    return [notice.context for notice in registry.FILE_REGISTRY[CODE].func(feed, CTX)]


def missing(row, stop_id, timezone, parent_row, parent):
    return {
        "csvRowNumber": row,
        "stopId": stop_id,
        "stopTimezone": timezone,
        "parentCsvRowNumber": parent_row,
        "parentStation": parent,
    }


def test_any_non_station_with_a_timezone_under_a_parent_without_one_is_reported():
    assert fire(STOPS) == [
        missing(14, "TZC", "America/Chicago", 13, "TZST"),
        missing(16, "TZB", "Europe/London", 15, "TZP"),
        missing(19, "TZN", "UTC", 13, "TZST"),
        missing(21, "TZW", "UTC", 13, "TZST"),
        missing(24, "TZF", "+01:00", 13, "TZST"),
    ]


def test_a_parent_with_its_own_timezone_or_a_child_without_one_reports_nothing():
    rows = [
        stop(2, "ST", STATION, None, "America/New_York"),
        stop(3, "A", STOP, "ST", "America/Chicago"),
        stop(4, "BARE", STATION),
        stop(5, "B", STOP, "BARE"),
    ]
    assert fire(rows) == []


def test_a_failed_stops_table_skips_the_rule():
    with pytest.raises(DependencyFailed):
        fire(STOPS, unindexable=frozenset({"stops.txt"}))
