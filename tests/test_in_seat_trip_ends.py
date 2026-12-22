from __future__ import annotations

import datetime

import pytest

from fakefeed import FakeFeed
from gtfs_validator.context import Context
from gtfs_validator.rules import registry
from gtfs_validator.rules._shared import in_seat, stop_time_trips

CODE = "transfer_with_suspicious_mid_trip_in_seat"
CTX = Context(date=datetime.date(2026, 7, 25), country_code="US")


class KeyedOnlyFeed(FakeFeed):
    def __init__(self, tables):
        super().__init__(tables)
        self.batches: list[list[object]] = []

    def rows(self, filename):
        if filename == "stop_times.txt":
            raise AssertionError("stop_times.txt must not be scanned whole")
        return super().rows(filename)

    def rows_for_keys(self, filename, column, values):
        assert (filename, column) == ("stop_times.txt", "trip_id")
        self.batches.append(list(values))
        return super().rows_for_keys(filename, column, values)


def stops(*stop_ids):
    return [{"_row_number": row, "stop_id": stop_id} for row, stop_id in enumerate(stop_ids, 2)]


def stop_times(*visits):
    return [
        {"_row_number": row, "trip_id": trip, "stop_id": stop, "stop_sequence": sequence}
        for row, (trip, stop, sequence) in enumerate(visits, 2)
    ]


def transfer(row, from_stop, to_stop, from_trip="TA", to_trip="TB", transfer_type=4):
    return {
        "_row_number": row,
        "from_stop_id": from_stop,
        "to_stop_id": to_stop,
        "from_trip_id": from_trip,
        "to_trip_id": to_trip,
        "transfer_type": transfer_type,
    }


def run(visits, transfers, stop_ids=("P1", "P2", "P3")):
    registry.load_rules()
    feed = KeyedOnlyFeed(
        {
            "stops.txt": stops(*stop_ids),
            "stop_times.txt": stop_times(*visits),
            "transfers.txt": transfers,
        }
    )
    notices = registry.FILE_REGISTRY[CODE].func(feed, CTX)
    reported = [
        (n.context["csvRowNumber"], n.context["stopIdFieldName"], n.context["stopId"])
        for n in notices
    ]
    return reported, feed


def straight(trip):
    return [(trip, "P1", 1), (trip, "P2", 2), (trip, "P3", 3)]


def test_only_the_trips_named_by_in_seat_transfers_are_read():
    visits = [visit for trip in ("TA", "TB", "TC", "TD") for visit in straight(trip)]
    reported, feed = run(
        visits,
        [transfer(2, "P2", "P2"), transfer(3, "P2", "P2", "TC", "TD", transfer_type=0)],
    )
    assert reported == [(2, "from_stop_id", "P2"), (2, "to_stop_id", "P2")]
    assert feed.batches == [["TA", "TB"]]
    assert feed.cache == {}


def test_many_named_trips_are_read_in_bounded_batches():
    trips = [f"T{number}" for number in range(150)]
    visits = [visit for trip in trips for visit in straight(trip)]
    transfers = [
        transfer(row, "P3", "P1", trip, trips[(row - 1) % len(trips)])
        for row, trip in enumerate(trips, 2)
    ]
    transfers.append(transfer(200, "P2", "P2", None, None))
    reported, feed = run(visits, transfers)
    assert reported == []
    assert max(map(len, feed.batches)) <= stop_time_trips.BATCH_TRIPS
    assert sorted(key for batch in feed.batches for key in batch) == sorted([*trips, ""])


@pytest.mark.parametrize(
    ("visits", "expected"),
    [
        pytest.param(
            [("TA", "P1", 1), ("TA", "P2", 5), ("TA", "P3", 5)],
            [(2, "from_stop_id", "P2")],
            id="tie-on-last-takes-the-later-row",
        ),
        pytest.param(
            [("TA", "P3", 9), ("TA", "P2", 5)],
            [(2, "from_stop_id", "P2")],
            id="sequence-beats-row-order",
        ),
        pytest.param(
            [("TA", "P1", 0), ("TA", "P2", None)], [], id="unset-sequence-after-zero-is-later"
        ),
        pytest.param(
            [("TA", "P2", None), ("TA", "P1", 0)],
            [(2, "from_stop_id", "P2")],
            id="unset-sequence-before-zero-is-earlier",
        ),
        pytest.param(
            [("TA", "P2", 1), ("TA", "P1", None)],
            [],
            id="unset-sequence-sorts-first",
        ),
        pytest.param(
            [("TA", "P1", 1), ("TA", "P2", 2), ("TA", None, 3)],
            [(2, "from_stop_id", "P2")],
            id="a-trip-can-end-on-an-unset-stop-id",
        ),
        pytest.param(
            [("TA", "P2", 1), ("TA", "P2", 2), ("TA", "P1", 3)],
            [(2, "from_stop_id", "P2")],
            id="visited-twice-mid-trip",
        ),
        pytest.param([("TA", "P2", 1), ("TA", "P1", 2), ("TA", "P2", 3)], [], id="loop-ends-there"),
        pytest.param([("TA", None, 1)], [], id="no-usable-row"),
        pytest.param([("TC", "P2", 1)], [], id="trip-absent"),
    ],
)
def test_the_from_stop_is_compared_with_the_last_stop_time(visits, expected):
    reported, _ = run(visits, [transfer(2, "P2", None, "TA", None)])
    assert reported == expected


@pytest.mark.parametrize(
    ("visits", "expected"),
    [
        pytest.param(
            [("TB", "P1", 5), ("TB", "P2", 5), ("TB", "P3", 6)],
            [(2, "to_stop_id", "P2")],
            id="tie-on-first-takes-the-earlier-row",
        ),
        pytest.param(
            [("TB", None, 1), ("TB", "P2", 2), ("TB", "P3", 3)],
            [(2, "to_stop_id", "P2")],
            id="a-trip-can-start-on-an-unset-stop-id",
        ),
        pytest.param([("TB", "P1", 1), ("TB", "P2", None)], [], id="unset-sequence-is-before-one"),
    ],
)
def test_the_to_stop_is_compared_with_the_first_stop_time(visits, expected):
    reported, _ = run(visits, [transfer(2, None, "P2", None, "TB")])
    assert reported == expected


@pytest.mark.parametrize("transfer_type", [4, 5])
def test_both_in_seat_types_report_in_transfer_order_then_direction(transfer_type):
    visits = straight("TA") + straight("TB")
    reported, _ = run(
        visits,
        [
            transfer(2, "P2", "P3", "TB", "TA", transfer_type),
            transfer(3, "P1", "P2", "TA", "TA", transfer_type),
        ],
    )
    assert reported == [
        (2, "from_stop_id", "P2"),
        (2, "to_stop_id", "P3"),
        (3, "from_stop_id", "P1"),
        (3, "to_stop_id", "P2"),
    ]


def test_a_stop_missing_from_stops_draws_nothing():
    reported, _ = run(straight("TA"), [transfer(2, "P2", None, "TA", None)], stop_ids=("P1",))
    assert reported == []


def test_only_the_named_stops_are_kept_as_visited():
    feed = FakeFeed({"stop_times.txt": stop_times(*straight("TA"))})
    ends = in_seat.trip_ends(feed, {"TA": {"P2", "ELSEWHERE"}})
    assert ends == {"TA": ("P1", "P3", {"P2"})}


def test_the_notice_names_the_trip_before_the_stop():
    registry.load_rules()
    feed = FakeFeed(
        {
            "stops.txt": stops("P1", "P2", "P3"),
            "stop_times.txt": stop_times(*straight("TA")),
            "transfers.txt": [transfer(2, "P2", None, "TA", None)],
        }
    )
    (notice,) = registry.FILE_REGISTRY[CODE].func(feed, CTX)
    assert list(notice.context.items()) == [
        ("csvRowNumber", 2),
        ("tripIdFieldName", "from_trip_id"),
        ("tripId", "TA"),
        ("stopIdFieldName", "from_stop_id"),
        ("stopId", "P2"),
    ]
