from __future__ import annotations

import json
import zipfile

from geojsonfeed import RING
from gtfs_validator.cli import main
from gtfs_validator.htmlreport import esc
from gtfs_validator.report import dumps_json, write_text

TABLES = {
    "agency.txt": "agency_id,agency_name,agency_url,agency_timezone\n"
    "1,Acme Transit,https://example.com,America/New_York\n",
    "stops.txt": "stop_id,stop_name,stop_lat,stop_lon\nS1,Main St,40.7,-74.0\n",
    "routes.txt": "route_id,agency_id,route_short_name,route_type\nR1,1,10,3\n",
    "trips.txt": "route_id,service_id,trip_id\nR1,WEEK,T1\n",
    "stop_times.txt": "trip_id,arrival_time,departure_time,stop_id,stop_sequence\n"
    "T1,08:00:00,08:00:00,S1,1\n",
    "calendar.txt": "service_id,monday,tuesday,wednesday,thursday,friday,saturday,"
    "sunday,start_date,end_date\nWEEK,1,1,1,1,1,0,0,20260101,20261231\n",
}


def feature_text(identifier: str) -> str:
    coordinates = json.dumps(RING)
    return (
        f'{{"id":"{identifier}","type":"Feature","properties":{{}},'
        f'"geometry":{{"type":"Polygon","coordinates":{coordinates}}}}}'
    )


def run_feed(tmp_path, *features: str):
    feed = tmp_path / "feed.zip"
    body = ",".join(features)
    with zipfile.ZipFile(feed, "w") as archive:
        for name, text in TABLES.items():
            archive.writestr(name, text)
        archive.writestr(
            "locations.geojson",
            f'{{"type":"FeatureCollection","features":[{body}]}}',
        )
    out = tmp_path / "out"
    code = main(["-i", str(feed), "-o", str(out), "-d", "2026-06-01"])
    return code, out


def test_a_lone_surrogate_feature_id_loads_without_a_system_error(tmp_path):
    code, out = run_feed(tmp_path, feature_text(r"A\ud800B"))
    assert code == 0
    assert json.loads((out / "system_errors.json").read_text()) == {"notices": []}


def test_a_lone_surrogate_in_a_geometry_type_loads_without_a_system_error(tmp_path):
    code, out = run_feed(tmp_path, feature_text(r"A\udc00B").replace("Polygon", r"Poly\ud800gon"))
    assert code == 0
    assert json.loads((out / "system_errors.json").read_text()) == {"notices": []}


def test_a_surrogate_id_reaching_a_notice_leaves_report_json_complete_and_escaped(tmp_path):
    code, out = run_feed(tmp_path, feature_text(r"A\ud800B"), feature_text(r"A\ud800B"))
    assert code == 0
    raw = (out / "report.json").read_bytes()
    assert b'"featureId":"A\\ud800B"' in raw
    report = json.loads(raw)
    duplicate = next(n for n in report["notices"] if n["code"] == "duplicate_geo_json_key")
    assert duplicate["sampleNotices"][0]["featureId"] == "A\ud800B"
    assert json.loads((out / "system_errors.json").read_bytes()) == {"notices": []}


def test_a_surrogate_id_reaching_a_notice_is_a_numeric_reference_in_report_html(tmp_path):
    _, out = run_feed(tmp_path, feature_text(r"A\ud800B"), feature_text(r"A\ud800B"))
    page = (out / "report.html").read_bytes()
    assert b"&quot;A&#55296;B&quot;" in page


def test_a_valid_pair_is_written_whole(tmp_path):
    _, out = run_feed(tmp_path, feature_text(r"A😀B"), feature_text(r"A😀B"))
    report = json.loads((out / "report.json").read_text(encoding="utf-8"))
    duplicate = next(n for n in report["notices"] if n["code"] == "duplicate_geo_json_key")
    assert duplicate["sampleNotices"][0]["featureId"] == "A\U0001f600B"
    assert "A\U0001f600B".encode() in (out / "report.html").read_bytes()


def test_dumps_json_escapes_a_lone_surrogate_as_gson_does():
    assert dumps_json({"x": "a\ud800b\udc00"}) == '{"x":"a\\ud800b\\udc00"}'
    assert dumps_json({"x": "a\ud800b"}, html_safe=False) == '{"x":"a\\ud800b"}'


def test_dumps_json_leaves_a_pair_whole():
    assert dumps_json({"x": "\U0001f600"}) == '{"x":"\U0001f600"}'


def test_write_text_writes_escaped_surrogate_text_in_full(tmp_path):
    path = tmp_path / "r.json"
    write_text(dumps_json({"x": "a\ud800b", "y": 1}), path)
    assert json.loads(path.read_bytes()) == {"x": "a\ud800b", "y": 1}


def test_esc_writes_a_lone_surrogate_as_its_decimal_reference():
    assert esc("a\ud800b\udc00") == "a&#55296;b&#56320;"


def test_esc_leaves_a_pair_alone():
    assert esc("a\U0001f600b") == "a\U0001f600b"
