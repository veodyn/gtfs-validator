import datetime
import zipfile

import pytest

from gtfs_validator.notices import NoticeContainer
from gtfs_validator.pipeline import run_validation

FEED_INFO_HEADER = (
    "feed_publisher_name,feed_publisher_url,feed_lang,feed_start_date,feed_end_date,"
    "feed_version,feed_contact_email\n"
)
FEED_INFO_ROW = "Pub,https://example.com,en,20260101,20261231,1,a@example.com\n"
TRANSLATIONS = "table_name,field_name,language,translation,record_id\nstops,stop_name,fr,Un,S1\n"
TRANSLATIONS_HEADER = "table_name,field_name,language,translation,record_id\n"
SHORT_TRANSLATIONS_ROW = TRANSLATIONS + "stops,stop_name\n"

BASE = {
    "agency.txt": "agency_id,agency_name,agency_url,agency_timezone,agency_lang\n"
    "A,Agency,https://example.com,America/New_York,en\n",
    "routes.txt": "route_id,agency_id,route_short_name,route_long_name,route_type\nR1,A,1,Main,3\n",
    "stops.txt": "stop_id,stop_name,stop_lat,stop_lon\nS1,One,40.7000,-74.0000\n"
    "S2,Two,40.7100,-74.0100\n",
    "shapes.txt": "shape_id,shape_pt_lat,shape_pt_lon,shape_pt_sequence\n"
    "SH,40.7000,-74.0000,1\nSH,40.7100,-74.0100,2\n",
    "trips.txt": "route_id,service_id,trip_id,trip_headsign,shape_id\nR1,WK,T1,Two,SH\n",
    "stop_times.txt": "trip_id,arrival_time,departure_time,stop_id,stop_sequence\n"
    "T1,08:00:00,08:00:00,S1,1\nT1,08:10:00,08:10:00,S2,2\n",
    "calendar.txt": "service_id,monday,tuesday,wednesday,thursday,friday,saturday,sunday,"
    "start_date,end_date\nWK,1,1,1,1,1,1,1,20260101,20261231\n",
    "feed_info.txt": FEED_INFO_HEADER + FEED_INFO_ROW,
}


def validate(tmp_path, threads=1, **changes):
    entries = dict(BASE)
    for key, body in changes.items():
        name = key.replace("__", ".")
        if body is None:
            entries.pop(name, None)
        else:
            entries[name] = body
    path = tmp_path / "feed.zip"
    with zipfile.ZipFile(path, "w") as zf:
        for name, body in entries.items():
            zf.writestr(name, body)
    notices = NoticeContainer()
    run_validation(
        path, notices, NoticeContainer(), validation_date=datetime.date(2026, 6, 1), threads=threads
    )
    return notices


def files_reported(notices, code):
    return [n.context["filename"] for n in notices.in_order() if n.code == code]


@pytest.mark.parametrize("threads", [1, 2])
def test_a_header_only_feed_info_is_reported_as_a_missing_recommended_file(tmp_path, threads):
    notices = validate(tmp_path, threads=threads, feed_info__txt=FEED_INFO_HEADER)
    assert files_reported(notices, "missing_recommended_file") == ["feed_info.txt"]
    assert files_reported(notices, "missing_required_file") == []


def test_a_feed_info_of_blank_lines_is_reported_as_a_missing_recommended_file(tmp_path):
    notices = validate(tmp_path, feed_info__txt=FEED_INFO_HEADER + "\n\n")
    assert files_reported(notices, "missing_recommended_file") == ["feed_info.txt"]


@pytest.mark.parametrize("translations", [TRANSLATIONS, TRANSLATIONS_HEADER])
def test_a_header_only_feed_info_beside_translations_is_a_missing_required_file(
    tmp_path, translations
):
    notices = validate(tmp_path, feed_info__txt=FEED_INFO_HEADER, translations__txt=translations)
    assert files_reported(notices, "missing_required_file") == ["feed_info.txt"]
    assert files_reported(notices, "missing_recommended_file") == []


def test_a_feed_info_with_a_row_draws_neither_notice(tmp_path):
    notices = validate(tmp_path, translations__txt=TRANSLATIONS)
    assert files_reported(notices, "missing_recommended_file") == []
    assert files_reported(notices, "missing_required_file") == []


def test_a_zero_byte_feed_info_skips_the_validator(tmp_path):
    notices = validate(tmp_path, feed_info__txt="", translations__txt=TRANSLATIONS)
    assert files_reported(notices, "missing_recommended_file") == []
    assert files_reported(notices, "missing_required_file") == []


def test_a_feed_info_whose_only_row_is_unparsable_skips_the_validator(tmp_path):
    notices = validate(
        tmp_path,
        feed_info__txt="feed_publisher_name,feed_publisher_url,feed_lang\n,https://example.com,en\n",
    )
    assert files_reported(notices, "missing_recommended_file") == []


def test_an_absent_feed_info_is_only_recommended_without_translations(tmp_path):
    notices = validate(tmp_path, feed_info__txt=None)
    assert files_reported(notices, "missing_recommended_file") == ["feed_info.txt"]
    assert files_reported(notices, "missing_required_file") == []


def test_an_absent_feed_info_is_required_beside_translations(tmp_path):
    notices = validate(tmp_path, feed_info__txt=None, translations__txt=TRANSLATIONS)
    assert files_reported(notices, "missing_required_file") == ["feed_info.txt"]
    assert files_reported(notices, "missing_recommended_file") == []


@pytest.mark.parametrize("translations", [SHORT_TRANSLATIONS_ROW, ""])
def test_unusable_translations_skip_the_validator(tmp_path, translations):
    notices = validate(tmp_path, feed_info__txt=None, translations__txt=translations)
    assert files_reported(notices, "missing_required_file") == []
    assert files_reported(notices, "missing_recommended_file") == []


def test_an_unrelated_unusable_table_does_not_skip_the_validator(tmp_path):
    notices = validate(tmp_path, feed_info__txt=None, levels__txt="level_id,level_index\nL1,0\nL2\n")
    assert files_reported(notices, "missing_recommended_file") == ["feed_info.txt"]


def test_feed_info_is_reported_before_stops_as_the_jar_orders_them(tmp_path):
    notices = validate(
        tmp_path,
        feed_info__txt=FEED_INFO_HEADER,
        translations__txt="table_name,field_name,language,translation,record_id\n"
        "routes,route_long_name,fr,Principal,R1\n",
        stops__txt=None,
        stop_times__txt=None,
    )
    assert files_reported(notices, "missing_required_file") == [
        "stop_times.txt",
        "feed_info.txt",
        "stops.txt",
    ]


def test_stops_is_not_required_when_locations_geojson_is_present(tmp_path):
    notices = validate(
        tmp_path,
        stops__txt=None,
        stop_times__txt=None,
        locations__geojson='{"type":"FeatureCollection","features":[]}',
    )
    assert "stops.txt" not in files_reported(notices, "missing_required_file")


def test_stops_is_required_when_neither_is_present(tmp_path):
    notices = validate(tmp_path, stops__txt=None, stop_times__txt=None)
    assert "stops.txt" in files_reported(notices, "missing_required_file")
