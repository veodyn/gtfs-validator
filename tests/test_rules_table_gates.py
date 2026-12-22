from __future__ import annotations

import datetime
import json
import zipfile

import pytest

from fakefeed import FakeFeed
from gtfs_validator.cli import main
from gtfs_validator.context import Context
from gtfs_validator.rules import registry

CTX = Context(date=datetime.date(2026, 7, 27), country_code="US")

DISTANCE_CODE = "forbidden_shape_dist_traveled"
NETWORK_CODE = "route_networks_specified_in_more_than_one_file"
TRIP_ROUTE_CODE = "transfer_with_invalid_trip_and_route"
TRIP_STOP_CODE = "transfer_with_invalid_trip_and_stop"
ZONE_CODE = "stop_without_zone_id"


def fire(code, tables, *failed):
    registry.load_rules()
    feed = FakeFeed(tables, unindexable=frozenset(failed))
    return [notice.context for notice in registry.FILE_REGISTRY[code].func(feed, CTX)]


NETWORK_TABLES = {
    "routes.txt": [{"_row_number": 2, "route_id": "R1", "network_id": "N1"}],
    "route_networks.txt": [{"_row_number": 2, "route_id": "R1", "network_id": "N1"}],
    "networks.txt": [{"_row_number": 2, "network_id": "N1"}],
}


def conflicting_files(tables, *failed):
    return [context["fileNameB"] for context in fire(NETWORK_CODE, tables, *failed)]


def test_healthy_network_tables_report_both_conflicts():
    assert conflicting_files(NETWORK_TABLES) == ["route_networks.txt", "networks.txt"]


@pytest.mark.parametrize("failed", ["routes.txt", "route_networks.txt", "networks.txt"])
def test_any_table_injected_into_the_network_id_validator_silences_it(failed):
    assert conflicting_files(NETWORK_TABLES, failed) == []


@pytest.mark.parametrize(
    ("absent", "remaining"),
    [("route_networks.txt", "networks.txt"), ("networks.txt", "route_networks.txt")],
)
def test_an_absent_optional_network_file_does_not_silence_the_other(absent, remaining):
    tables = {name: rows for name, rows in NETWORK_TABLES.items() if name != absent}
    assert conflicting_files(tables) == [remaining]


TRANSFER_TABLES = {
    "transfers.txt": [
        {"_row_number": 2, "from_trip_id": "T1", "from_route_id": "R2", "from_stop_id": "S2"}
    ],
    "trips.txt": [{"_row_number": 2, "trip_id": "T1", "route_id": "R1"}],
    "stop_times.txt": [{"_row_number": 2, "trip_id": "T1", "stop_id": "S1"}],
    "stops.txt": [{"_row_number": 2, "stop_id": "S1"}, {"_row_number": 3, "stop_id": "S2"}],
}


@pytest.mark.parametrize("code", [TRIP_ROUTE_CODE, TRIP_STOP_CODE])
def test_healthy_transfer_tables_report_the_mismatched_trip(code):
    assert [context["csvRowNumber"] for context in fire(code, TRANSFER_TABLES)] == [2]


@pytest.mark.parametrize("code", [TRIP_ROUTE_CODE, TRIP_STOP_CODE])
@pytest.mark.parametrize("failed", ["transfers.txt", "trips.txt", "stop_times.txt", "stops.txt"])
def test_any_table_injected_into_the_transfer_trip_validator_silences_it(code, failed):
    assert fire(code, TRANSFER_TABLES, failed) == []


def test_an_absent_optional_stops_file_does_not_silence_the_trip_route_mismatch():
    tables = {name: rows for name, rows in TRANSFER_TABLES.items() if name != "stops.txt"}
    assert [context["routeId"] for context in fire(TRIP_ROUTE_CODE, tables)] == ["R2"]


ZONE_TABLES = {
    "stops.txt": [
        {"_row_number": 2, "stop_id": "S1", "stop_name": "One"},
        {"_row_number": 3, "stop_id": "S2", "stop_name": "Two"},
    ],
    "fare_rules.txt": [
        {"_row_number": 2, "route_id": "R1", "origin_id": "Z"},
        {"_row_number": 3, "route_id": "GHOST", "origin_id": "Z"},
    ],
    "routes.txt": [{"_row_number": 2, "route_id": "R1"}],
    "trips.txt": [
        {"_row_number": 2, "trip_id": "T1", "route_id": "R1"},
        {"_row_number": 3, "trip_id": "T2", "route_id": "GHOST"},
    ],
    "stop_times.txt": [
        {"_row_number": 2, "trip_id": "T1", "stop_id": "S1"},
        {"_row_number": 3, "trip_id": "T2", "stop_id": "S2"},
    ],
}


def stops_without_zone(tables, *failed):
    return [context["stopId"] for context in fire(ZONE_CODE, tables, *failed)]


def test_only_a_zoned_route_present_in_routes_counts_for_a_stop():
    assert stops_without_zone(ZONE_TABLES) == ["S1"]


@pytest.mark.parametrize(
    "failed", ["stops.txt", "fare_rules.txt", "stop_times.txt", "trips.txt", "routes.txt"]
)
def test_any_table_injected_into_the_stop_zone_validator_silences_it(failed):
    assert stops_without_zone(ZONE_TABLES, failed) == []


def test_a_routes_file_with_no_rows_leaves_no_stop_without_a_zone():
    assert stops_without_zone({**ZONE_TABLES, "routes.txt": []}) == []


def report_for(tmp_path, files):
    archive_path = tmp_path / "feed.zip"
    with zipfile.ZipFile(archive_path, "w") as archive:
        for filename, text in files.items():
            archive.writestr(filename, text)
    main(["-i", str(archive_path), "-o", str(tmp_path / "out"), "-d", "2026-07-27"])
    report = json.loads((tmp_path / "out" / "report.json").read_text())
    return {notice["code"]: notice["sampleNotices"] for notice in report["notices"]}


ZONE_DISTANCE_HEADER = "trip_id,stop_id,location_group_id,stop_sequence,shape_dist_traveled\n"
ZONE_DISTANCE_ROWS = "T1,S1,,1,0\nT1,,G1,2,2.5\n"


@pytest.mark.parametrize("trailing_rows", ["", "short\n"], ids=["healthy", "failed_table"])
def test_a_distance_on_a_zone_is_reported_whether_or_not_stop_times_failed(tmp_path, trailing_rows):
    notices = report_for(
        tmp_path,
        {"stop_times.txt": ZONE_DISTANCE_HEADER + ZONE_DISTANCE_ROWS + trailing_rows},
    )
    assert notices[DISTANCE_CODE] == [
        {
            "csvRowNumber": 3,
            "tripId": "T1",
            "locationGroupId": "G1",
            "locationId": "",
            "shapeDistTraveled": 2.5,
        }
    ]


NETWORK_FEED = {
    "routes.txt": "route_id,route_type,route_short_name,network_id\nR1,3,One,N1\n",
    "networks.txt": "network_id\nN1\n",
}
TRANSFER_FEED = {
    "routes.txt": "route_id,route_type,route_short_name\nR1,3,One\nR2,3,Two\n",
    "trips.txt": "route_id,service_id,trip_id\nR1,C,T1\n",
    "stop_times.txt": "trip_id,stop_id,stop_sequence\nT1,S1,1\n",
    "transfers.txt": "from_trip_id,from_route_id,transfer_type\nT1,R2,0\n",
}
ZONE_FEED = {
    "stops.txt": "stop_id,stop_name,stop_lat,stop_lon,zone_id\nS1,One,40.0,-73.0,\n",
    "fare_rules.txt": "fare_id,route_id,origin_id\nF1,R1,Z\n",
    "routes.txt": "route_id,route_type,route_short_name\nR1,3,One\n",
    "trips.txt": "route_id,service_id,trip_id\nR1,C,T1\n",
    "stop_times.txt": "trip_id,stop_id,stop_sequence\nT1,S1,1\n",
}


@pytest.mark.parametrize(
    ("code", "files", "required"),
    [
        (NETWORK_CODE, NETWORK_FEED, "routes.txt"),
        (TRIP_ROUTE_CODE, TRANSFER_FEED, "stop_times.txt"),
        (TRIP_ROUTE_CODE, TRANSFER_FEED, "trips.txt"),
        (ZONE_CODE, ZONE_FEED, "routes.txt"),
        (ZONE_CODE, ZONE_FEED, "trips.txt"),
        (ZONE_CODE, ZONE_FEED, "stop_times.txt"),
    ],
)
def test_an_absent_required_file_silences_the_validator_end_to_end(tmp_path, code, files, required):
    healthy, without = tmp_path / "healthy", tmp_path / "without"
    healthy.mkdir()
    without.mkdir()
    assert code in report_for(healthy, files)
    remaining = {name: text for name, text in files.items() if name != required}
    assert code not in report_for(without, remaining)


def test_the_first_row_of_a_repeated_trip_id_decides_its_route():
    repeated = [*ZONE_TABLES["trips.txt"], {"_row_number": 4, "trip_id": "T1", "route_id": "GHOST"}]
    assert stops_without_zone({**ZONE_TABLES, "trips.txt": repeated}) == ["S1"]
