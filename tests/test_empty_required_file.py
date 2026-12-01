import zipfile

from gtfs_validator.reading import open_feed_view

AGENCY_HEADER = "agency_id,agency_name,agency_url,agency_timezone\n"
AGENCY = AGENCY_HEADER + "1,Acme Transit,https://example.com,America/New_York\n"
ROUTES_HEADER = "route_id,agency_id,route_short_name,route_type\n"


def feed(tmp_path, **overrides):
    files = {
        "agency.txt": AGENCY,
        "stops.txt": "stop_id,stop_name,stop_lat,stop_lon\nS1,Main St,40.7,-74.0\n",
        "routes.txt": ROUTES_HEADER + "R1,1,10,3\n",
        "trips.txt": "route_id,service_id,trip_id\nR1,WEEK,T1\n",
        "stop_times.txt": "trip_id,arrival_time,departure_time,stop_id,stop_sequence\n"
        "T1,08:00:00,08:00:00,S1,1\n",
        "calendar.txt": "service_id,monday,tuesday,wednesday,thursday,friday,saturday,"
        "sunday,start_date,end_date\nWEEK,1,1,1,1,1,0,0,20260101,20261231\n",
    }
    files.update(overrides)
    path = tmp_path / "feed.zip"
    with zipfile.ZipFile(path, "w") as zf:
        for name, body in files.items():
            zf.writestr(name, body)
    return path


def samples(tmp_path, **overrides):
    with open_feed_view(feed(tmp_path, **overrides)) as loaded:
        return [
            notice.context
            for group in loaded.notices.grouped().values()
            for notice in group
            if notice.code == "empty_required_file"
        ]


def test_a_required_file_with_only_a_header_is_reported(tmp_path):
    assert samples(tmp_path, **{"agency.txt": AGENCY_HEADER}) == [{"filename": "agency.txt"}]


def test_a_complete_feed_draws_nothing(tmp_path):
    assert samples(tmp_path) == []


def test_an_optional_file_with_only_a_header_draws_nothing(tmp_path):
    assert samples(tmp_path, **{"calendar.txt": "service_id,monday\n"}) == []


def test_a_zero_byte_required_file_is_empty_file_instead(tmp_path):
    assert samples(tmp_path, **{"agency.txt": ""}) == []


def test_blank_lines_after_the_header_are_still_no_data(tmp_path):
    assert samples(tmp_path, **{"agency.txt": AGENCY_HEADER + "\n   \n\n"}) == [
        {"filename": "agency.txt"}
    ]


def test_a_dropped_empty_row_leaves_the_file_without_data(tmp_path):
    assert samples(tmp_path, **{"agency.txt": AGENCY_HEADER + '""\n'}) == [
        {"filename": "agency.txt"}
    ]


def test_an_unparsable_row_suppresses_it(tmp_path):
    assert samples(tmp_path, **{"agency.txt": AGENCY_HEADER + "1,Acme\n"}) == []


def test_a_header_error_suppresses_it(tmp_path):
    assert samples(tmp_path, **{"agency.txt": "agency_id,agency_name,agency_url\n"}) == []


def test_a_header_without_a_line_terminator_is_still_reported(tmp_path):
    assert samples(tmp_path, **{"agency.txt": AGENCY_HEADER.rstrip("\n")}) == [
        {"filename": "agency.txt"}
    ]


def test_the_table_stays_indexable_so_references_into_it_still_fail(tmp_path):
    with open_feed_view(feed(tmp_path, **{"agency.txt": AGENCY_HEADER})) as loaded:
        assert list(loaded.view.rows("agency.txt")) == []
        assert "agency.txt" in loaded.tables


def test_every_empty_required_file_is_reported_in_load_order(tmp_path):
    found = samples(
        tmp_path,
        **{
            "agency.txt": AGENCY_HEADER,
            "routes.txt": ROUTES_HEADER,
            "trips.txt": "route_id,service_id,trip_id\n",
            "stop_times.txt": "trip_id,arrival_time,departure_time,stop_id,stop_sequence\n",
        },
    )
    assert found == [
        {"filename": "agency.txt"},
        {"filename": "routes.txt"},
        {"filename": "trips.txt"},
        {"filename": "stop_times.txt"},
    ]
