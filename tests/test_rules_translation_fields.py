from __future__ import annotations

import datetime

import pytest

from fakefeed import FakeFeed
from gtfs_validator.context import Context
from gtfs_validator.rules import registry

CTX = Context(date=datetime.date(2026, 12, 1), country_code="US")

UNKNOWN_FIELD_NAME = "translation_unknown_field_name"
UNKNOWN_FIELD_VALUE = "translation_unknown_field_value"

TRANSLATE_PROBE_ROWS = [
    ("stops", "stop_name", "fr", "A", None, None),
    ("stops", "bogus_field", "fr", "A", None, None),
    ("stops", "stop_name", "de", None, None, "Stop A"),
    ("stops", "stop_name", "fr", None, None, "Nope"),
    ("stops", "stop_name", "es", "A", None, "Nope"),
    ("stops", "stop_desc", "fr", None, None, "something"),
    ("stops", "stop_id", "fr", None, None, "Z"),
    ("stops", "stop_id", "de", None, None, "A"),
    ("routes", "route_color", "fr", None, None, "000000"),
    ("routes", "route_type", "fr", None, None, "7"),
    ("routes", "route_url", "fr", None, None, "https://nope.example.com"),
    ("routes", "route_short_name", "fr", None, None, "9"),
    ("agency", "agency_timezone", "fr", None, None, "Nope/Zone"),
    ("agency", "agency_lang", "fr", None, None, "xx"),
    ("agency", "agency_phone", "fr", None, None, "000"),
    ("agency", "agency_id", "fr", None, None, "NOAG"),
    ("feed_info", "feed_publisher_name", "fr", None, None, "Nobody"),
    ("feed_info", "feed_lang", "fr", None, None, "zz"),
    ("frequencies", "headway_secs", "fr", "T1", None, None),
    ("levels", "level_name", "fr", None, None, "Ground"),
    ("stop_times", "stop_headsign", "fr", "T1", "1", None),
    ("stop_times", "bogus_field", "fr", "T1", None, None),
    ("stops", "bogus_two", "fr", None, None, None),
    ("stops", "stop_name", "it", None, None, None),
    ("stops", "bogus_three", "fr", "A", "EXTRA", None),
    ("stops", "stop_lat", "fr", None, None, "40.0"),
    ("stops", "stop_name", "pt", "NOPE", None, None),
    ("trips", "trip_headsign", "fr", None, None, "North"),
    ("trips", "trip_headsign", "de", None, None, "South"),
    ("trips", "trip_short_name", "fr", None, None, "Short"),
]


def translations(rows):
    return [
        {
            "_row_number": number,
            "table_name": table,
            "field_name": field,
            "language": language,
            "translation": "Valeur",
            "record_id": record_id,
            "record_sub_id": sub_id,
            "field_value": field_value,
        }
        for number, (table, field, language, record_id, sub_id, field_value) in enumerate(
            rows, start=2
        )
    ]


def probe_tables(rows=TRANSLATE_PROBE_ROWS):
    return {
        "agency.txt": [
            {
                "_row_number": 2,
                "agency_id": "AG",
                "agency_name": "Agency",
                "agency_url": "https://example.com",
                "agency_timezone": "America/New_York",
                "agency_lang": "en",
                "agency_phone": "555-1234",
            }
        ],
        "stops.txt": [
            {"_row_number": 2, "stop_id": "A", "stop_name": "Stop A", "stop_lat": 40.0},
            {"_row_number": 3, "stop_id": "B", "stop_name": "Stop B", "stop_lat": 40.001},
        ],
        "routes.txt": [
            {
                "_row_number": 2,
                "route_id": "R1",
                "route_short_name": "1",
                "route_type": 3,
                "route_color": "FFFFFF",
                "route_url": "https://example.com/r1",
            }
        ],
        "trips.txt": [{"_row_number": 2, "trip_id": "T1", "trip_headsign": "North"}],
        "stop_times.txt": [
            {"_row_number": 2, "trip_id": "T1", "stop_id": "A", "stop_sequence": 1},
            {"_row_number": 3, "trip_id": "T1", "stop_id": "B", "stop_sequence": 2},
        ],
        "feed_info.txt": [{"_row_number": 2, "feed_publisher_name": "Pub", "feed_lang": "en"}],
        "levels.txt": [],
        "translations.txt": translations(rows),
    }


def fire(code, tables=None, unindexable=frozenset()):
    registry.load_rules()
    feed = FakeFeed(probe_tables() if tables is None else tables, unindexable=unindexable)
    return [notice.context for notice in registry.FILE_REGISTRY[code].func(feed, CTX)]


def unknown_value(row, table, field, value):
    return {"csvRowNumber": row, "tableName": table, "fieldName": field, "fieldValue": value}


MEASURED_ON_TRANSLATE = {
    UNKNOWN_FIELD_NAME: [
        {"csvRowNumber": 3, "tableName": "stops", "fieldName": "bogus_field"},
        {"csvRowNumber": 23, "tableName": "stop_times", "fieldName": "bogus_field"},
        {"csvRowNumber": 24, "tableName": "stops", "fieldName": "bogus_two"},
        {"csvRowNumber": 26, "tableName": "stops", "fieldName": "bogus_three"},
    ],
    UNKNOWN_FIELD_VALUE: [
        unknown_value(5, "stops", "stop_name", "Nope"),
        unknown_value(6, "stops", "stop_name", "Nope"),
        unknown_value(7, "stops", "stop_desc", "something"),
        unknown_value(8, "stops", "stop_id", "Z"),
        unknown_value(12, "routes", "route_url", "https://nope.example.com"),
        unknown_value(13, "routes", "route_short_name", "9"),
        unknown_value(16, "agency", "agency_phone", "000"),
        unknown_value(17, "agency", "agency_id", "NOAG"),
        unknown_value(18, "feed_info", "feed_publisher_name", "Nobody"),
        unknown_value(21, "levels", "level_name", "Ground"),
        unknown_value(30, "trips", "trip_headsign", "South"),
        unknown_value(31, "trips", "trip_short_name", "Short"),
    ],
    "translation_unexpected_value": [
        {"csvRowNumber": 6, "fieldName": "record_id", "fieldValue": "A"}
    ],
    "translation_foreign_key_violation": [
        {"csvRowNumber": 28, "tableName": "stops", "recordId": "NOPE", "recordSubId": ""}
    ],
    "translation_unknown_table_name": [{"csvRowNumber": 20, "tableName": "frequencies"}],
}


@pytest.mark.parametrize(("code", "expected"), sorted(MEASURED_ON_TRANSLATE.items()))
def test_the_translate_probe_matches_the_jar_in_row_order(code, expected):
    assert fire(code) == expected


def test_an_unknown_field_name_stops_the_record_id_checks():
    missing = [
        row for row in fire("missing_required_field") if row["filename"] == "translations.txt"
    ]
    assert missing == [
        {"filename": "translations.txt", "csvRowNumber": 25, "fieldName": "record_id"}
    ]


def test_a_field_is_known_by_the_parent_schema_not_the_parent_header():
    rows = [("stops", "stop_desc", "fr", "A", None, None)]
    assert fire(UNKNOWN_FIELD_NAME, probe_tables(rows)) == []
    assert fire("translation_foreign_key_violation", probe_tables(rows)) == []


def test_an_unknown_table_is_reported_before_its_field_is_looked_at():
    rows = [("nosuchtable", "bogus", "fr", "X", None, None)]
    assert fire(UNKNOWN_FIELD_NAME, probe_tables(rows)) == []
    assert fire("translation_unknown_table_name", probe_tables(rows)) == [
        {"csvRowNumber": 2, "tableName": "nosuchtable"}
    ]


@pytest.mark.parametrize(
    ("table", "field", "value"),
    [
        ("routes", "route_color", "000000"),
        ("routes", "route_type", "7"),
        ("agency", "agency_timezone", "Nope/Zone"),
        ("agency", "agency_lang", "xx"),
        ("feed_info", "feed_lang", "zz"),
        ("stops", "stop_lat", "40.0"),
    ],
)
def test_a_column_whose_getter_is_not_a_string_is_never_compared(table, field, value):
    rows = [(table, field, "fr", None, None, value)]
    assert fire(UNKNOWN_FIELD_VALUE, probe_tables(rows)) == []


def test_a_value_present_in_any_row_is_known():
    rows = [("stops", "stop_name", "fr", None, None, "Stop B")]
    assert fire(UNKNOWN_FIELD_VALUE, probe_tables(rows)) == []


def test_an_empty_field_value_matches_any_parent_row_whose_getter_returns_empty():
    tables = probe_tables(
        [
            ("stops", "stop_desc", "fr", None, None, ""),
            ("stops", "stop_name", "de", None, None, ""),
            ("stops", "stop_code", "es", None, None, ""),
            ("stops", "stop_id", "it", None, None, ""),
        ]
    )
    tables["stops.txt"] = [
        {"_row_number": 2, "stop_id": "A", "stop_name": "Stop A", "stop_code": "ca"},
        {"_row_number": 3, "stop_id": "B", "stop_name": "Stop B", "stop_code": ""},
    ]
    assert fire(UNKNOWN_FIELD_VALUE, tables) == [
        unknown_value(3, "stops", "stop_name", ""),
        unknown_value(5, "stops", "stop_id", ""),
    ]


def test_an_empty_field_value_against_a_header_only_parent_is_unknown():
    tables = probe_tables([("levels", "level_name", "fr", None, None, "")])
    assert fire(UNKNOWN_FIELD_VALUE, tables) == [unknown_value(2, "levels", "level_name", "")]


def test_a_failed_table_anywhere_silences_both_new_codes():
    for code in (UNKNOWN_FIELD_NAME, UNKNOWN_FIELD_VALUE):
        assert fire(code, unindexable=frozenset({"stops.txt"})) == []


def test_the_first_pass_over_standard_fields_is_gone():
    rows = [("stops", "stop_name", None, "A", None, None)]
    missing = [
        row
        for row in fire("missing_required_field", probe_tables(rows))
        if row["filename"] == "translations.txt"
    ]
    assert missing == []
