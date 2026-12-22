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

AGENCY_ID_CODE = "missing_required_agency_id"
FIELD_CODE = "missing_required_field"
RECOMMENDED_CODE = "missing_recommended_field"

ONE_AGENCY = [{"_row_number": 2, "agency_id": None, "agency_name": "Solo"}]
TWO_AGENCIES = [*ONE_AGENCY, {"_row_number": 3, "agency_id": None, "agency_name": "Duo"}]
FARES = [{"_row_number": 2, "fare_id": "F1", "agency_id": None}]
ROUTES = [{"_row_number": 2, "route_id": "R1", "agency_id": None}]
NAMELESS_CARD = [
    {"_row_number": 2, "fare_media_id": "M1", "fare_media_name": None, "fare_media_type": 2}
]
WALKWAY_WITHOUT_LENGTH = [{"_row_number": 2, "pathway_id": "P1", "pathway_mode": 1, "length": None}]
JOIN_RULES = [{"_row_number": 2, "from_stop_id": "S1", "to_stop_id": None}]
STOP_TIMES = [
    {"_row_number": 2, "stop_id": "S1", "location_group_id": None, "location_id": None},
    {"_row_number": 3, "stop_id": None, "location_group_id": None, "location_id": None},
    {"_row_number": 4, "stop_id": None, "location_group_id": "G1", "location_id": None},
]


def reported(code, tables, *failed):
    registry.load_rules()
    feed = FakeFeed(tables, unindexable=frozenset(failed))
    return [
        (notice.context["filename"], notice.context["csvRowNumber"])
        for notice in registry.FILE_REGISTRY[code].func(feed, CTX)
    ]


def agency_id_tables(agencies):
    return {"agency.txt": agencies, "fare_attributes.txt": FARES, "routes.txt": ROUTES}


def recommended_tables():
    return {
        **agency_id_tables(ONE_AGENCY),
        "fare_media.txt": NAMELESS_CARD,
        "pathways.txt": WALKWAY_WITHOUT_LENGTH,
    }


@pytest.mark.parametrize(
    ("failed", "expected"),
    [
        (
            (),
            [("fare_attributes.txt", 2), ("routes.txt", 2), ("agency.txt", 2), ("agency.txt", 3)],
        ),
        (("routes.txt",), [("fare_attributes.txt", 2), ("agency.txt", 2), ("agency.txt", 3)]),
        (("fare_attributes.txt",), [("routes.txt", 2), ("agency.txt", 2), ("agency.txt", 3)]),
        (("agency.txt",), []),
    ],
)
def test_a_failed_table_silences_only_the_required_agency_id_sources_injected_with_it(
    failed, expected
):
    assert reported(AGENCY_ID_CODE, agency_id_tables(TWO_AGENCIES), *failed) == expected


@pytest.mark.parametrize(
    ("failed", "silenced"),
    [
        ((), set()),
        (("routes.txt",), {"routes.txt"}),
        (("fare_attributes.txt",), {"fare_attributes.txt"}),
        (("agency.txt",), {"agency.txt", "fare_attributes.txt", "routes.txt"}),
        (("fare_media.txt", "pathways.txt"), set()),
    ],
)
def test_a_failed_table_silences_only_the_recommended_field_sources_injected_with_it(
    failed, silenced
):
    healthy_order = [
        "fare_media.txt",
        "pathways.txt",
        "agency.txt",
        "fare_attributes.txt",
        "routes.txt",
    ]
    assert reported(RECOMMENDED_CODE, recommended_tables(), *failed) == [
        (filename, 2) for filename in healthy_order if filename not in silenced
    ]


@pytest.mark.parametrize("failed", ["fare_leg_join_rules.txt", "networks.txt", "routes.txt"])
def test_any_table_injected_into_the_fare_leg_join_rule_validator_silences_it(failed):
    assert reported(FIELD_CODE, {"fare_leg_join_rules.txt": JOIN_RULES}, failed) == []


def test_a_table_not_injected_into_the_fare_leg_join_rule_validator_does_not_silence_it():
    assert reported(FIELD_CODE, {"fare_leg_join_rules.txt": JOIN_RULES}, "stops.txt") == [
        ("fare_leg_join_rules.txt", 2)
    ]


@pytest.mark.parametrize("failed", [(), ("stop_times.txt",)])
def test_a_stop_time_naming_no_geography_is_reported_whether_or_not_its_table_failed(failed):
    assert reported(FIELD_CODE, {"stop_times.txt": STOP_TIMES}, *failed) == [("stop_times.txt", 3)]


@pytest.mark.parametrize("failed", [(), ("stop_times.txt",)])
def test_a_stop_times_declaring_no_geography_column_reports_no_missing_stop_id(failed):
    rows = [{"_row_number": 2, "trip_id": "T1", "stop_sequence": 1}]
    assert reported(FIELD_CODE, {"stop_times.txt": rows}, *failed) == []


def report_for(tmp_path, files):
    archive_path = tmp_path / "feed.zip"
    with zipfile.ZipFile(archive_path, "w") as archive:
        for filename, text in files.items():
            archive.writestr(filename, text)
    main(["-i", str(archive_path), "-o", str(tmp_path / "out"), "-d", "2026-07-27"])
    report = json.loads((tmp_path / "out" / "report.json").read_text())
    return {notice["code"]: notice["sampleNotices"] for notice in report["notices"]}


def test_an_absent_routes_file_leaves_the_agency_rows_reported_end_to_end(tmp_path):
    notices = report_for(
        tmp_path,
        {
            "agency.txt": "agency_name,agency_url,agency_timezone\n"
            "Solo,http://a.com,America/New_York\n"
            "Duo,http://b.com,America/New_York\n"
        },
    )
    assert notices[AGENCY_ID_CODE] == [
        {"filename": "agency.txt", "csvRowNumber": 2, "agencyName": "Solo"},
        {"filename": "agency.txt", "csvRowNumber": 3, "agencyName": "Duo"},
    ]


def test_clean_rows_of_an_unparsable_stop_times_are_reported_end_to_end(tmp_path):
    notices = report_for(
        tmp_path,
        {
            "stop_times.txt": "trip_id,stop_id,stop_sequence\nT1,S1,1\nT1,,2\nshort\n",
        },
    )
    assert notices[FIELD_CODE] == [
        {"filename": "stop_times.txt", "csvRowNumber": 3, "fieldName": "stop_id"}
    ]
