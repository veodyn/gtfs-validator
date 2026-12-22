from __future__ import annotations

import datetime

import pytest

from fakefeed import FakeFeed
from gtfs_validator.context import Context
from gtfs_validator.rules import registry
from gtfs_validator.rules._shared import shape_points

CTX = Context(date=datetime.date(2026, 7, 25), country_code="US")


class CountingFeed(FakeFeed):
    def __init__(self, tables, forbidden=frozenset()):
        super().__init__(tables)
        self.forbidden = forbidden
        self.keyed_reads: list[str] = []

    def rows(self, filename):
        if filename in self.forbidden:
            raise AssertionError(f"{filename} must not be scanned whole")
        return super().rows(filename)

    def rows_where(self, filename, column, value):
        self.keyed_reads.append(value)
        return super().rows_where(filename, column, value)

    def rows_for_keys(self, filename, column, values):
        self.keyed_reads.extend(values)
        return super().rows_for_keys(filename, column, values)


def point(row, shape_id, sequence, distance=0.0):
    return {
        "_row_number": row,
        "shape_id": shape_id,
        "shape_pt_sequence": sequence,
        "shape_dist_traveled": distance,
        "shape_pt_lat": 40.0,
        "shape_pt_lon": -73.0,
    }


def many_shapes(count):
    return [point(row, f"SH{row}", 1) for row in range(2, 2 + count)]


def test_shape_points_are_read_one_shape_at_a_time_and_never_scanned_whole():
    feed = CountingFeed({"shapes.txt": many_shapes(50)}, forbidden=frozenset({"shapes.txt"}))
    groups = shape_points.by_shape(feed)
    assert feed.keyed_reads == []
    first_id, first_points = next(groups)
    assert feed.keyed_reads == [first_id]
    assert [row["shape_id"] for row in first_points] == [first_id]
    next(groups)
    assert len(feed.keyed_reads) == 2


def test_only_shape_ids_are_held_in_the_feed_cache():
    feed = CountingFeed({"shapes.txt": many_shapes(50)}, forbidden=frozenset({"shapes.txt"}))
    for _ in shape_points.by_shape(feed):
        pass
    assert list(feed.cache.values()) == [shape_points.shape_order(feed)]
    assert all(isinstance(shape_id, str) for shape_id in shape_points.shape_order(feed))


def test_the_shape_order_is_computed_once_and_the_points_are_not_cached():
    feed = CountingFeed({"shapes.txt": many_shapes(5)})
    assert shape_points.shape_order(feed) is shape_points.shape_order(feed)
    list(shape_points.by_shape(feed))
    list(shape_points.by_shape(feed))
    assert len(feed.keyed_reads) == 10


def test_a_point_with_sequence_zero_is_kept_and_a_point_without_one_is_dropped():
    rows = [point(2, "A", 1), point(3, "A", 0), point(4, "A", None), point(5, "B", None)]
    feed = CountingFeed({"shapes.txt": rows})
    assert [shape_id for shape_id, _ in shape_points.by_shape(feed)] == ["A"]
    ((_, points),) = shape_points.by_shape(feed)
    assert [row["_row_number"] for row in points] == [3, 2]


@pytest.mark.parametrize(
    "transfers",
    [None, [], [{"_row_number": 2, "from_stop_id": "S1", "to_stop_id": "S2", "transfer_type": 0}]],
)
def test_trip_ends_is_not_built_without_an_in_seat_transfer(transfers):
    registry.load_rules()
    tables = {"stops.txt": [{"_row_number": 2, "stop_id": "S1"}]}
    if transfers is not None:
        tables["transfers.txt"] = transfers
    feed = CountingFeed(tables, forbidden=frozenset({"stop_times.txt"}))
    rule = registry.FILE_REGISTRY["transfer_with_suspicious_mid_trip_in_seat"].func
    assert list(rule(feed, CTX)) == []
    assert feed.keyed_reads == []
    assert feed.cache == {}
