import datetime
import zipfile

from gtfs_validator.notices import NoticeContainer
from gtfs_validator.pipeline import run_validation

TRIP_IDS = ["T0", "T1", "T2", "T3", "T4", "T5", "T6", "TK1", "TK2", "TL"]
JAR_ORDER_ON_TSGROUP = ["T1", "TL", "TK2", "TK1", "T3", "T4", "T0", "T5", "T2", "T6"]


def stop_key(trip_id):
    return "K" if trip_id.startswith("TK") else trip_id


def tsgroup_entries():
    stops = {}
    stop_lines = []
    for index, trip_id in enumerate(TRIP_IDS):
        key = stop_key(trip_id)
        if key not in stops:
            stops[key] = (f"A{key}", f"B{key}")
            stop_lines.append(f"A{key},A{key},{40.0 + index * 0.01:.4f},-74.0\n")
            stop_lines.append(f"B{key},B{key},{40.5 + index * 0.01:.4f},-74.0\n")
    stop_time_lines = []
    for trip_id in TRIP_IDS:
        first, second = stops[stop_key(trip_id)]
        stop_time_lines.append(f"{trip_id},08:00:00,08:00:00,{first},1\n")
        stop_time_lines.append(f"{trip_id},08:01:00,08:01:00,{second},2\n")
    return {
        "agency.txt": "agency_id,agency_name,agency_url,agency_timezone,agency_lang\n"
        "A,Agency,https://example.com,America/New_York,en\n",
        "routes.txt": "route_id,agency_id,route_short_name,route_long_name,route_type\n"
        "R1,A,1,Main,3\n",
        "calendar.txt": "service_id,monday,tuesday,wednesday,thursday,friday,saturday,sunday,"
        "start_date,end_date\nWK,1,1,1,1,1,1,1,20260101,20261231\n",
        "stops.txt": "stop_id,stop_name,stop_lat,stop_lon\n" + "".join(stop_lines),
        "trips.txt": "route_id,service_id,trip_id,trip_headsign\n"
        + "".join(f"R1,WK,{trip_id},Two\n" for trip_id in TRIP_IDS),
        "stop_times.txt": "trip_id,arrival_time,departure_time,stop_id,stop_sequence\n"
        + "".join(stop_time_lines),
    }


def test_fast_travel_groups_come_out_in_the_v9_jars_order(tmp_path):
    path = tmp_path / "tsgroup.zip"
    with zipfile.ZipFile(path, "w") as zf:
        for name, body in tsgroup_entries().items():
            zf.writestr(name, body)
    notices = NoticeContainer()
    run_validation(path, notices, NoticeContainer(), validation_date=datetime.date(2026, 6, 1))
    reported = [
        n.context["tripId"]
        for n in notices.in_order()
        if n.code == "fast_travel_between_consecutive_stops"
    ]
    assert reported == JAR_ORDER_ON_TSGROUP
