from __future__ import annotations

import datetime
import json
import zipfile

from fakefeed import FakeFeed
from gtfs_validator.javahash import multimap_order
from gtfs_validator.notices import NoticeContainer
from gtfs_validator.pipeline import run_validation
from gtfs_validator.rules import registry
from zoneoverlap import CODE, CTX, H8, H9, H10, H11, ZONES, square, stop_time

FLEX_TRIPS = [f"F{index}" for index in range(8)]
FIXED_TRIPS = [f"N{index}" for index in range(20)]


class CountingFeed(FakeFeed):
    def __init__(self, tables):
        super().__init__(tables)
        self.fetched: list[object] = []

    def rows_where(self, filename, column, value):
        self.fetched.append(value)
        return super().rows_where(filename, column, value)


def fixed_stop_time(row, trip_id, sequence):
    return {
        "_row_number": row,
        "trip_id": trip_id,
        "stop_sequence": sequence,
        "stop_id": f"S{sequence}",
        "arrival_time": H8 + sequence * 60,
        "departure_time": H8 + sequence * 60,
    }


def mixed_rows():
    rows = []
    for trip_id in FIXED_TRIPS:
        rows.extend(fixed_stop_time(len(rows) + 2, trip_id, sequence) for sequence in (1, 2, 3))
    for trip_id in FLEX_TRIPS:
        rows.append(stop_time(len(rows) + 2, trip_id, 1, "L1", H8, H10))
        rows.append(stop_time(len(rows) + 2, trip_id, 2, "L2", H9, H11))
    return rows


def fire(feed):
    registry.load_rules()
    return [notice.context for notice in registry.FILE_REGISTRY[CODE].func(feed, CTX)]


def test_only_trips_with_a_location_id_are_fetched():
    feed = CountingFeed({"stop_times.txt": mixed_rows(), "locations.geojson": ZONES})
    reported = fire(feed)
    assert sorted(feed.fetched) == sorted(FLEX_TRIPS)
    assert sorted(n["tripId"] for n in reported) == sorted(FLEX_TRIPS)


def test_a_feed_with_zones_but_no_flex_stop_times_fetches_no_trip():
    rows = [fixed_stop_time(2 + index, "N0", index + 1) for index in range(3)]
    feed = CountingFeed({"stop_times.txt": rows, "locations.geojson": ZONES})
    assert fire(feed) == []
    assert feed.fetched == []


def test_flex_trips_keep_the_order_of_the_whole_trip_multimap():
    feed = CountingFeed({"stop_times.txt": mixed_rows(), "locations.geojson": ZONES})
    whole = multimap_order([*FIXED_TRIPS, *FLEX_TRIPS])
    expected = [trip_id for trip_id in whole if trip_id in FLEX_TRIPS]
    assert expected != multimap_order(FLEX_TRIPS)
    assert [n["tripId"] for n in fire(feed)] == expected


def test_a_row_missing_a_window_end_is_not_paired():
    rows = [
        stop_time(2, "F0", 1, "L1", H8, None),
        stop_time(3, "F0", 2, "L2", H9, H11),
        stop_time(4, "F0", 3, "L1", H8, H10),
    ]
    feed = CountingFeed({"stop_times.txt": rows, "locations.geojson": ZONES})
    assert [(n["stopSequence1"], n["stopSequence2"]) for n in fire(feed)] == [(2, 3)]


def flex_entries(stop_time_header, stop_time_lines):
    zones = {
        "type": "FeatureCollection",
        "features": [
            {
                "id": feature_id,
                "type": "Feature",
                "properties": {},
                "geometry": {"type": "Polygon", "coordinates": square(x, 40.0, 1.0)},
            }
            for feature_id, x in (("L1", -73.0), ("L2", -72.5))
        ],
    }
    return {
        "agency.txt": "agency_id,agency_name,agency_url,agency_timezone\n"
        "A,Agency,https://example.com,America/New_York\n",
        "routes.txt": "route_id,agency_id,route_short_name,route_type\nR1,A,1,3\n",
        "calendar.txt": "service_id,monday,tuesday,wednesday,thursday,friday,saturday,sunday,"
        "start_date,end_date\nWK,1,1,1,1,1,1,1,20260101,20261231\n",
        "stops.txt": "stop_id,stop_name,stop_lat,stop_lon\nS1,One,40.5,-73.5\nS2,Two,40.6,-73.5\n",
        "trips.txt": "route_id,service_id,trip_id\nR1,WK,N0\nR1,WK,F0\n",
        "stop_times.txt": stop_time_header + "".join(stop_time_lines),
        "locations.geojson": json.dumps(zones),
    }


def validate(tmp_path, entries):
    path = tmp_path / "flex.zip"
    with zipfile.ZipFile(path, "w") as archive:
        for name, body in entries.items():
            archive.writestr(name, body)
    notices, system_errors = NoticeContainer(), NoticeContainer()
    run_validation(path, notices, system_errors, validation_date=datetime.date(2026, 6, 1))
    reported = [n.context["tripId"] for n in notices.in_order() if n.code == CODE]
    return reported, list(system_errors.in_order())


def test_the_stored_feed_reports_a_flex_trip_beside_a_fixed_one(tmp_path):
    header = (
        "trip_id,stop_sequence,stop_id,location_id,arrival_time,departure_time,"
        "start_pickup_drop_off_window,end_pickup_drop_off_window,pickup_type,drop_off_type\n"
    )
    lines = [
        "N0,1,S1,,08:00:00,08:00:00,,,0,0\n",
        "N0,2,S2,,08:10:00,08:10:00,,,0,0\n",
        "F0,1,,L1,,,08:00:00,10:00:00,2,3\n",
        "F0,2,,L2,,,09:00:00,11:00:00,2,3\n",
    ]
    assert validate(tmp_path, flex_entries(header, lines)) == (["F0"], [])


def test_the_stored_feed_without_a_location_id_column_reports_nothing(tmp_path):
    header = "trip_id,stop_sequence,stop_id,arrival_time,departure_time\n"
    lines = ["N0,1,S1,08:00:00,08:00:00\n", "N0,2,S2,08:10:00,08:10:00\n"]
    assert validate(tmp_path, flex_entries(header, lines)) == ([], [])
