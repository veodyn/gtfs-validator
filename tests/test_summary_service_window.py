from __future__ import annotations

import json
import zipfile

from gtfs_validator.cli import main
from test_summary_features import CLEAN_FEED

INACTIVE_CALENDAR = (
    "service_id,monday,tuesday,wednesday,thursday,friday,saturday,sunday,start_date,end_date\n"
    "WEEK,0,0,0,0,0,0,0,20260401,20260801\n"
)
EMPTY_WINDOW = {"feedServiceWindowStart": "", "feedServiceWindowEnd": ""}


def _run(tmp_path, members: dict[str, str]) -> tuple[dict, str]:
    feed = tmp_path / "feed.zip"
    with zipfile.ZipFile(feed, "w") as archive:
        for name, text in members.items():
            archive.writestr(name, text)
    main(["-i", str(feed), "-o", str(tmp_path / "out"), "-d", "2026-06-01"])
    report = json.loads((tmp_path / "out" / "report.json").read_bytes())
    page = (tmp_path / "out" / "report.html").read_text(encoding="utf-8")
    return report["summary"]["feedInfo"], page


def _window(feed_info: dict) -> dict:
    return {key: value for key, value in feed_info.items() if key.startswith("feedServiceWindow")}


def test_a_calendar_with_no_active_day_still_writes_empty_bounds(tmp_path):
    feed_info, page = _run(tmp_path, {**CLEAN_FEED, "calendar.txt": INACTIVE_CALENDAR})
    assert _window(feed_info) == EMPTY_WINDOW
    assert "<dd >Service Window:</dd>" in page


def test_a_feed_with_no_calendar_file_still_writes_empty_bounds(tmp_path):
    members = {name: text for name, text in CLEAN_FEED.items() if name != "calendar.txt"}
    feed_info, _ = _run(tmp_path, members)
    assert _window(feed_info) == EMPTY_WINDOW


def test_an_empty_calendar_with_no_calendar_dates_still_writes_empty_bounds(tmp_path):
    feed_info, _ = _run(tmp_path, {**CLEAN_FEED, "calendar.txt": ""})
    assert _window(feed_info) == EMPTY_WINDOW


def test_an_empty_trips_file_leaves_the_bounds_out(tmp_path):
    feed_info, page = _run(tmp_path, {**CLEAN_FEED, "trips.txt": ""})
    assert _window(feed_info) == {}
    assert "Service Window:" not in page
