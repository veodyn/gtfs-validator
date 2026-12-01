import datetime
import zipfile

from fakefeed import FakeFeed
from gtfs_validator.notices import NoticeContainer
from gtfs_validator.pipeline import run_validation
from gtfs_validator.rules._shared.intervals import build_service_intervals

ALL_DAYS = 0b1111111
WEEKDAYS = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")


def calendar(service_id, start, end):
    row = {"service_id": service_id, "start_date": start, "end_date": end}
    row.update(dict.fromkeys(WEEKDAYS, 1))
    return row


def test_a_service_with_only_a_reversed_calendar_row_has_no_interval():
    feed = FakeFeed({"calendar.txt": [calendar("S1", 20260907, 20260906)]})
    assert "S1" not in build_service_intervals(feed)


def test_a_reversed_calendar_row_is_skipped_while_a_valid_row_still_counts():
    feed = FakeFeed(
        {
            "calendar.txt": [
                calendar("S1", 20260901, 20260930),
                calendar("S1", 20260907, 20260906),
            ]
        }
    )
    interval = build_service_intervals(feed)["S1"]
    assert interval.first_active_date() == datetime.date(2026, 9, 1)
    assert interval.last_active_date() == datetime.date(2026, 9, 30)


def test_a_reversed_calendar_row_leaves_the_service_to_its_calendar_dates():
    feed = FakeFeed(
        {
            "calendar.txt": [calendar("S1", 20260907, 20260906)],
            "calendar_dates.txt": [{"service_id": "S1", "date": 20260910, "exception_type": 1}],
        }
    )
    interval = build_service_intervals(feed)["S1"]
    assert interval.intervals() == [(datetime.date(2026, 9, 10), datetime.date(2026, 9, 10))]


def test_an_ordered_calendar_row_still_builds_its_interval():
    feed = FakeFeed({"calendar.txt": [calendar("S1", 20260901, 20260903)]})
    interval = build_service_intervals(feed)["S1"]
    assert interval.intervals() == [(datetime.date(2026, 9, 1), datetime.date(2026, 9, 3))]


FEED_WITH_A_REVERSED_SERVICE = {
    "agency.txt": "agency_id,agency_name,agency_url,agency_timezone,agency_lang\n"
    "A,Agency,https://example.com,America/New_York,en\n",
    "routes.txt": "route_id,agency_id,route_short_name,route_long_name,route_type\nR1,A,1,Main,3\n",
    "stops.txt": "stop_id,stop_name,stop_lat,stop_lon\nS1,One,40.7000,-74.0000\n"
    "S2,Two,40.7100,-74.0100\n",
    "shapes.txt": "shape_id,shape_pt_lat,shape_pt_lon,shape_pt_sequence\n"
    "SH,40.7000,-74.0000,1\nSH,40.7100,-74.0100,2\n",
    "trips.txt": "route_id,service_id,trip_id,trip_headsign,shape_id\nR1,WK,T1,Two,SH\nR1,RV,T2,Two,SH\n",
    "stop_times.txt": "trip_id,arrival_time,departure_time,stop_id,stop_sequence\n"
    "T1,08:00:00,08:00:00,S1,1\nT1,08:10:00,08:10:00,S2,2\n"
    "T2,09:00:00,09:00:00,S1,1\nT2,09:10:00,09:10:00,S2,2\n",
    "calendar.txt": "service_id,monday,tuesday,wednesday,thursday,friday,saturday,sunday,"
    "start_date,end_date\nWK,1,1,1,1,1,1,1,20260101,20260131\nRV,1,1,1,1,1,1,1,20260301,20260201\n",
    "calendar_dates.txt": "service_id,date,exception_type\nRV,20260310,1\n",
    "feed_info.txt": "feed_publisher_name,feed_publisher_url,feed_lang,feed_start_date,"
    "feed_end_date,feed_version,feed_contact_email\n"
    "Pub,https://example.com,en,20260101,20260131,1,a@example.com\n",
}


def validate(tmp_path, entries, threads=1):
    path = tmp_path / "feed.zip"
    with zipfile.ZipFile(path, "w") as zf:
        for name, body in entries.items():
            zf.writestr(name, body)
    notices = NoticeContainer()
    system_errors = NoticeContainer()
    run_validation(
        path, notices, system_errors, validation_date=datetime.date(2026, 6, 1), threads=threads
    )
    return notices, system_errors


def test_a_reversed_calendar_row_no_longer_aborts_the_service_window_validators(tmp_path):
    notices, system_errors = validate(tmp_path, FEED_WITH_A_REVERSED_SERVICE)
    assert [n.code for n in system_errors.in_order()] == []
    outside = [n.context for n in notices.in_order() if n.code == "service_window_outside_feed_period"]
    assert outside == [
        {
            "serviceId": "RV",
            "serviceWindowStartDate": "2026-03-10",
            "serviceWindowEndDate": "2026-03-10",
            "daysBeforeFeedStart": 0,
            "daysAfterFeedEnd": 38,
        }
    ]
