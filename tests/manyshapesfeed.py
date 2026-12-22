from __future__ import annotations

import datetime
import zipfile
from typing import NamedTuple

from gtfs_validator.container import open_feed
from gtfs_validator.context import Context
from gtfs_validator.notices import NoticeContainer
from gtfs_validator.reading import load_tables
from gtfs_validator.rules.parallel_partition import HOT_INDEXES
from gtfs_validator.schema import load_schemas
from gtfs_validator.store import FeedStore

CTX = Context(date=datetime.date(2026, 7, 1), country_code="US")
KINDS = ("far", "user_distance", "out_of_order", "many_matches", "silent")

HEADERS = {
    "agency.txt": "agency_id,agency_name,agency_url,agency_timezone",
    "calendar.txt": "service_id,monday,tuesday,wednesday,thursday,friday,saturday,sunday,"
    "start_date,end_date",
    "routes.txt": "route_id,agency_id,route_short_name,route_type",
    "stops.txt": "stop_id,stop_name,stop_lat,stop_lon",
    "trips.txt": "route_id,service_id,trip_id,shape_id",
    "stop_times.txt": "trip_id,arrival_time,departure_time,stop_id,stop_sequence,"
    "shape_dist_traveled",
    "shapes.txt": "shape_id,shape_pt_lat,shape_pt_lon,shape_pt_sequence,shape_dist_traveled",
}


class Geometry(NamedTuple):
    points: list[tuple]
    stops: list[tuple]


def _geometry(kind, stops_per_shape):
    middle = range(1, stops_per_shape + 1)
    east = 0.01 / (stops_per_shape + 1)
    line = [(0.0, 0.0, 0), (0.0, 0.005, 426), (0.0, 0.01, 853)]
    if kind == "far":
        return Geometry(line, [(0.003, east * i, "") for i in middle])
    if kind == "user_distance":
        long_line = [(0.0, 0.0, 0), (0.0, 0.05, 4265), (0.0, 0.1, 8530)]
        return Geometry(long_line, [(0.0, 0.02 + east * i, 8000 + i) for i in middle])
    if kind == "out_of_order":
        return Geometry(line, [(0.0, 0.01, ""), (0.0, 0.0, "")])
    if kind == "many_matches":
        excursions = [
            point
            for visit in range(25)
            for point in (
                (0.0, visit * 0.000001, ""),
                (0.01, visit * 0.001, ""),
                (0.01, visit * 0.001 + 0.0005, ""),
            )
        ]
        return Geometry(excursions, [(0.0, 0.0, ""), (0.01, 0.0245, "")])
    return Geometry(line, [(0.0, 0.0, ""), (0.0, 0.01, "")])


def many_shapes_tables(kinds, *, stops_per_shape=2, patterns_per_shape=1):
    rows = {name: [] for name in HEADERS}
    rows["agency.txt"].append("A1,Transit,http://example.com,America/New_York")
    rows["calendar.txt"].append("C1,1,1,1,1,1,0,0,20260101,20261231")
    rows["routes.txt"].append("R1,A1,1,3")
    for number, kind in enumerate(kinds):
        latitude, longitude = 40 + number % 100 * 0.05, -74.0 + number // 100 * 0.2
        points, stops = _geometry(kind, stops_per_shape)
        for index, (north, east, distance) in enumerate(points, start=1):
            rows["shapes.txt"].append(
                f"H{number},{latitude + north:.6f},{longitude + east:.6f},{index},{distance}"
            )
        for index, (north, east, _) in enumerate(stops):
            rows["stops.txt"].append(
                f"S{number}_{index},Stop {index},{latitude + north:.6f},{longitude + east:.6f}"
            )
        for pattern in range(patterns_per_shape):
            trip = f"T{number}_{pattern}"
            rows["trips.txt"].append(f"R1,C1,{trip},H{number}")
            visits = [*enumerate(stops), *[(len(stops) - 1, stops[-1])] * pattern]
            for sequence, (index, (_, _, distance)) in enumerate(visits, start=1):
                clock = f"{8 + sequence // 60:02d}:{sequence % 60:02d}:00"
                rows["stop_times.txt"].append(
                    f"{trip},{clock},{clock},S{number}_{index},{sequence},{distance}"
                )
    return rows


def write_tables(path, tables):
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, rows in tables.items():
            archive.writestr(name, "\n".join([HEADERS[name], *rows]) + "\n")


class StoredFeed(NamedTuple):
    path: object
    loads: dict
    present: frozenset


def stored_feed(folder, tables):
    archive, database = folder / "feed.zip", folder / "feed.sqlite"
    write_tables(archive, tables)
    feed = open_feed(archive)
    try:
        feed.walk(NoticeContainer())
        with FeedStore.open(database) as store:
            loads = load_tables(
                feed, archive, load_schemas(), store, NoticeContainer(), NoticeContainer(), "", 1
            )
            for table, column in HOT_INDEXES:
                store.create_index(table, column)
            store.commit()
        return StoredFeed(database, loads, frozenset(feed.entry_of))
    finally:
        feed.close()
