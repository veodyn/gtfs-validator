from __future__ import annotations

import datetime
import json
import zipfile
from importlib.resources import files

import pytest

from fakefeed import FakeFeed
from gtfs_validator.cli import main
from gtfs_validator.context import Context
from gtfs_validator.notices import Severity
from gtfs_validator.rules import registry

CTX = Context(date=datetime.date(2026, 6, 1), country_code="")
LICENSES = "licenses.txt"
KELVIN_SIGN = "\N{KELVIN SIGN}"
COLUMNS = ("licensed_table_name", "license_spdx_id", "custom_license_url")

PROBE_LIC_ALL = [
    ("", "MIT", ""),
    ("stops", "mit", ""),
    ("routes", "GPL-3.0", ""),
    ("trips", "gpl-3.0", ""),
    ("agency", "NotALicense", ""),
    ("calendar", "NotALicense", "https://example.com/l"),
    ("calendar_dates", "MIT", "https://example.com/l"),
    ("stop_times", "", ""),
    ("Stops", "Apache-2.0", ""),
    ("nosuchtable", "MIT", ""),
    ("stops.txt", "MIT", ""),
    ("licenses", "MIT", ""),
    ("areas", "MIT", ""),
    ("LOCATIONS.GEOJSON", "MIT", ""),
    ("locations", "MIT", ""),
    ("", "CC-BY-4.0", ""),
    (f"networ{KELVIN_SIGN}s", "MIT", ""),
    ("Shapes", "MIT", ""),
    ("shapes", "MIT", ""),
    ("Shapes", "MIT", ""),
    ("levels", f"chec{KELVIN_SIGN}mk", ""),
    ("pathways", "MIT OR Apache-2.0", ""),
    ("feed_info", "", "https://example.com/x"),
    ("", "", ""),
    ("locations.geojson", "MIT", ""),
    ("Locations.geojson", "mIt", ""),
]


def license_rows(cells):
    return [
        {"_row_number": number, **{c: (v or None) for c, v in zip(COLUMNS, row, strict=True)}}
        for number, row in enumerate(cells, start=2)
    ]


def spdx_field(row, value):
    return {
        "csvRowNumber": row,
        "fieldName": "license_spdx_id",
        "fieldValue": value,
        "filename": LICENSES,
    }


def table_field(row, value):
    return {
        "csvRowNumber": row,
        "fieldName": "licensed_table_name",
        "fieldValue": value,
        "filename": LICENSES,
    }


def duplicate(old, new, value):
    return {
        "filename": LICENSES,
        "oldCsvRowNumber": old,
        "newCsvRowNumber": new,
        "fieldName1": "licensed_table_name",
        "fieldValue1": value,
    }


MEASURED_LIC_ALL = {
    "deprecated_license_spdx_id": [spdx_field(4, "GPL-3.0"), spdx_field(5, "gpl-3.0")],
    "forbidden_license_spdx_id_or_custom_license_url": [
        {"csvRowNumber": 7, "filename": LICENSES},
        {"csvRowNumber": 8, "filename": LICENSES},
    ],
    "invalid_license_spdx_id": [
        spdx_field(6, "NotALicense"),
        spdx_field(7, "NotALicense"),
        spdx_field(22, f"chec{KELVIN_SIGN}mk"),
        spdx_field(23, "MIT OR Apache-2.0"),
    ],
    "licenses_unknown_table_name": [
        table_field(11, "nosuchtable"),
        table_field(12, "stops.txt"),
        table_field(18, f"networ{KELVIN_SIGN}s"),
    ],
    "missing_license_spdx_id_or_custom_license_url": [
        {"csvRowNumber": 9, "filename": LICENSES},
        {"csvRowNumber": 25, "filename": LICENSES},
    ],
    "duplicate_key": [
        duplicate(3, 10, "Stops"),
        duplicate(15, 16, "locations"),
        duplicate(2, 17, ""),
        duplicate(19, 20, "shapes"),
        duplicate(2, 25, ""),
        duplicate(15, 26, "locations.geojson"),
        duplicate(15, 27, "Locations.geojson"),
    ],
}

LICENSE_CODES = sorted(MEASURED_LIC_ALL)


def fire(code, cells=PROBE_LIC_ALL, unindexable=frozenset()):
    registry.load_rules()
    feed = FakeFeed({LICENSES: license_rows(cells)}, unindexable=unindexable)
    return [notice.context for notice in registry.FILE_REGISTRY[code].func(feed, CTX)]


@pytest.mark.parametrize(("code", "expected"), sorted(MEASURED_LIC_ALL.items()))
def test_probe_lic_all_matches_the_jar_in_row_order(code, expected):
    assert fire(code) == expected


@pytest.mark.parametrize(
    ("code", "severity"),
    [
        ("missing_license_spdx_id_or_custom_license_url", Severity.ERROR),
        ("forbidden_license_spdx_id_or_custom_license_url", Severity.ERROR),
        ("invalid_license_spdx_id", Severity.ERROR),
        ("deprecated_license_spdx_id", Severity.WARNING),
        ("licenses_unknown_table_name", Severity.WARNING),
        ("duplicate_key", Severity.ERROR),
    ],
)
def test_each_code_registers_with_the_jar_severity(code, severity):
    registry.load_rules()
    assert registry.FILE_REGISTRY[code].severity is severity


@pytest.mark.parametrize("code", LICENSE_CODES)
def test_probe_lic_clean_reports_nothing(code):
    clean = [
        ("", "CC-BY-4.0", ""),
        ("stops", "", "https://example.com/l"),
        ("locations.geojson", "MIT", ""),
    ]
    assert fire(code, clean) == []


@pytest.mark.parametrize("code", LICENSE_CODES)
def test_probe_lic_none_reports_nothing(code):
    registry.load_rules()
    assert list(registry.FILE_REGISTRY[code].func(FakeFeed({}), CTX)) == []


@pytest.mark.parametrize("code", LICENSE_CODES)
def test_probe_lic_short_stops_any_failed_table_silences_the_validator(code):
    assert fire(code, unindexable=frozenset({"stops.txt"})) == []


def test_probe_lic_only_spdx_reads_every_row_without_a_table_name_column_as_feed_wide():
    cells = [("", "MIT", ""), ("", "GPL-3.0", ""), ("", "nope", "")]
    assert fire("duplicate_key", cells) == [duplicate(2, 3, ""), duplicate(2, 4, "")]
    assert fire("deprecated_license_spdx_id", cells) == [spdx_field(3, "GPL-3.0")]
    assert fire("invalid_license_spdx_id", cells) == [spdx_field(4, "nope")]


def test_identical_table_names_are_left_to_the_primary_key_check():
    assert fire("duplicate_key", [("stops", "MIT", ""), ("stops", "MIT", "")]) == []


def test_the_spdx_list_is_the_one_bundled_in_the_pinned_jar():
    raw = json.loads(
        files("gtfs_validator.data").joinpath("spdx_licenses.json").read_text(encoding="utf-8")
    )
    licenses = raw["deprecated_by_license_id"]
    assert raw["_meta"]["licenseListVersion"] == "3.29.0"
    assert len(licenses) == 740
    assert sum(licenses.values()) == 32
    assert licenses["GPL-3.0"] is True
    assert licenses["GPL-3.0-only"] is False


def write_feed(tmp_path, extra):
    tables = {
        "agency.txt": "agency_id,agency_name,agency_url,agency_timezone,agency_lang\n"
        "1,Acme Transit,https://example.com,America/New_York,en\n",
        "stops.txt": "stop_id,stop_name,stop_lat,stop_lon\n"
        "S1,Main St,40.7,-74.0\nS2,Second St,40.71,-74.01\n",
        "routes.txt": "route_id,agency_id,route_short_name,route_long_name,route_type\n"
        "R1,1,10,Main Line,3\n",
        "trips.txt": "route_id,service_id,trip_id,trip_headsign\nR1,WEEK,T1,Downtown\n",
        "stop_times.txt": "trip_id,arrival_time,departure_time,stop_id,stop_sequence\n"
        "T1,08:00:00,08:00:00,S1,1\nT1,08:10:00,08:10:00,S2,2\n",
        "calendar.txt": "service_id,monday,tuesday,wednesday,thursday,friday,"
        "saturday,sunday,start_date,end_date\nWEEK,1,1,1,1,1,0,0,20260401,20260801\n",
        **extra,
    }
    path = tmp_path / "feed.zip"
    with zipfile.ZipFile(path, "w") as archive:
        for name, text in tables.items():
            archive.writestr(name, text)
    return path


def report_of(tmp_path, extra):
    out = tmp_path / "out"
    main(["-i", str(write_feed(tmp_path, extra)), "-o", str(out), "-d", "2026-06-01"])
    report = json.loads((out / "report.json").read_text(encoding="utf-8"))
    return {notice["code"]: notice["sampleNotices"] for notice in report["notices"]}


def licenses_csv(cells):
    return "licensed_table_name,license_spdx_id,custom_license_url\n" + "".join(
        ",".join(row) + "\n" for row in cells
    )


def test_probe_lic_all_reports_the_engine_duplicate_before_the_validator_ones(tmp_path):
    notices = report_of(tmp_path, {LICENSES: licenses_csv(PROBE_LIC_ALL)})
    assert notices["duplicate_key"] == [
        duplicate(19, 21, "Shapes"),
        *MEASURED_LIC_ALL["duplicate_key"],
    ]


def test_probe_lic_bad_geojson_a_malformed_locations_file_silences_the_validator(tmp_path):
    notices = report_of(
        tmp_path, {LICENSES: licenses_csv(PROBE_LIC_ALL), "locations.geojson": "{not json"}
    )
    assert notices["duplicate_key"] == [duplicate(19, 21, "Shapes")]
    assert not set(notices) & (set(LICENSE_CODES) - {"duplicate_key"})


def test_probe_lic_bad_url_an_invalid_custom_url_silences_the_validator(tmp_path):
    notices = report_of(
        tmp_path, {LICENSES: licenses_csv([("", "NotALicense", ""), ("stops", "MIT", "not a url")])}
    )
    assert "invalid_url" in notices
    assert not set(notices) & set(LICENSE_CODES)
