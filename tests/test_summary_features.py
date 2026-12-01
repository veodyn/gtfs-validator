from __future__ import annotations

import json
import zipfile

from gtfs_validator.cli import main

CLEAN_FEED = {
    "agency.txt": "agency_name,agency_url,agency_timezone\nDemo,https://example.com,UTC\n",
    "stops.txt": "stop_id,stop_name,stop_lat,stop_lon\nS1,Main St,40.7,-74.0\n",
    "routes.txt": "route_id,route_short_name,route_type\nR1,1,3\n",
    "trips.txt": "route_id,service_id,trip_id,trip_headsign\nR1,WEEK,T1,Downtown\n",
    "stop_times.txt": "trip_id,arrival_time,departure_time,stop_id,stop_sequence\n"
    "T1,08:00:00,08:00:00,S1,1\n",
    "calendar.txt": "service_id,monday,tuesday,wednesday,thursday,friday,saturday,sunday,"
    "start_date,end_date\nWEEK,1,1,1,1,1,0,0,20260401,20260801\n",
    "feed_info.txt": "feed_publisher_name,feed_publisher_url,feed_lang\n"
    "Demo,https://example.com,en\n",
    "licenses.txt": "licensed_table_name,license_spdx_id\nstops,CC-BY-4.0\n",
}


def _features(tmp_path) -> list[str]:
    feed = tmp_path / "licensed.zip"
    with zipfile.ZipFile(feed, "w") as archive:
        for name, text in CLEAN_FEED.items():
            archive.writestr(name, text)
    main(["-i", str(feed), "-o", str(tmp_path / "out"), "-d", "2026-06-01"])
    report = json.loads((tmp_path / "out" / "report.json").read_bytes())
    return report["summary"]["gtfsFeatures"]


def test_a_licenses_file_is_the_license_information_feature_after_feed_information(tmp_path):
    features = _features(tmp_path)
    assert features.index("License Information") == features.index("Feed Information") + 1


def test_the_license_feature_links_to_the_base_add_ons_anchor(tmp_path):
    _features(tmp_path)
    page = (tmp_path / "out" / "report.html").read_text(encoding="utf-8")
    assert (
        '<a href="https://gtfs.org/getting_started/features/base_add-ons/#license-information"'
        ' target="_blank">License Information</a>'
    ) in page
