from __future__ import annotations

import datetime

from fakefeed import FakeFeed
from gtfs_validator.context import Context
from gtfs_validator.rules import registry

CTX = Context(date=datetime.date(2026, 12, 1), country_code="US")


def transfer(row, from_stop="A", to_stop="B", transfer_type=0, min_transfer_time=None):
    return {
        "_row_number": row,
        "from_stop_id": from_stop,
        "to_stop_id": to_stop,
        "transfer_type": transfer_type,
        "min_transfer_time": min_transfer_time,
    }


def missing_in_transfers(tables, unindexable=frozenset()):
    registry.load_rules()
    feed = FakeFeed(tables, unindexable=unindexable)
    notices = registry.FILE_REGISTRY["missing_required_field"].func(feed, CTX)
    return [
        (notice.context["csvRowNumber"], notice.context["fieldName"])
        for notice in notices
        if notice.context["filename"] == "transfers.txt"
    ]


def test_a_minimum_time_transfer_without_its_time_is_reported():
    tables = {"transfers.txt": [transfer(2, transfer_type=2)]}
    assert missing_in_transfers(tables) == [(2, "min_transfer_time")]


def test_a_minimum_time_of_zero_is_present():
    tables = {"transfers.txt": [transfer(2, transfer_type=2, min_transfer_time=0)]}
    assert missing_in_transfers(tables) == []


def test_only_minimum_time_transfers_need_the_time():
    rows = [transfer(n, transfer_type=kind) for n, kind in enumerate((0, 1, 3, None), start=2)]
    assert missing_in_transfers({"transfers.txt": rows}) == []


def test_the_walk_probe_reports_the_entity_check_before_the_file_checks():
    rows = [
        transfer(10, from_stop=None, transfer_type=None),
        transfer(11, from_stop="C", to_stop="A", transfer_type=2),
        transfer(12, from_stop="C", to_stop="B", transfer_type=0),
    ]
    assert missing_in_transfers({"transfers.txt": rows}) == [
        (11, "min_transfer_time"),
        (10, "from_stop_id"),
    ]


def test_a_failed_transfers_table_keeps_the_per_row_check_and_drops_the_file_checks():
    rows = [
        transfer(2, transfer_type=2),
        transfer(3, from_stop="C", to_stop="A", transfer_type=2),
        transfer(5, from_stop=None, transfer_type=0),
    ]
    got = missing_in_transfers({"transfers.txt": rows}, frozenset({"transfers.txt"}))
    assert got == [(2, "min_transfer_time"), (3, "min_transfer_time")]


def test_a_failed_stop_times_table_does_not_silence_the_transfer_checks():
    rows = [transfer(2, transfer_type=2), transfer(3, from_stop=None, transfer_type=None)]
    tables = {"transfers.txt": rows, "stop_times.txt": []}
    got = missing_in_transfers(tables, frozenset({"stop_times.txt"}))
    assert got == [(2, "min_transfer_time"), (3, "from_stop_id")]


def test_a_failed_fare_leg_join_rules_table_does_not_silence_the_transfer_checks():
    rows = [transfer(2, transfer_type=2), transfer(3, from_stop=None, transfer_type=None)]
    tables = {"transfers.txt": rows, "fare_leg_join_rules.txt": []}
    got = missing_in_transfers(tables, frozenset({"fare_leg_join_rules.txt"}))
    assert got == [(2, "min_transfer_time"), (3, "from_stop_id")]


def test_a_transfer_missing_both_stop_ids_reports_both_in_row_order():
    rows = [transfer(2, from_stop=None, to_stop=None), transfer(3, from_stop=None, to_stop=None)]
    assert missing_in_transfers({"transfers.txt": rows}) == [
        (2, "from_stop_id"),
        (2, "to_stop_id"),
        (3, "from_stop_id"),
        (3, "to_stop_id"),
    ]


def test_an_in_seat_transfer_needs_the_trip_ids_instead_of_the_stop_ids():
    for transfer_type in (4, 5):
        rows = [transfer(2, from_stop=None, to_stop=None, transfer_type=transfer_type)]
        assert missing_in_transfers({"transfers.txt": rows}) == [
            (2, "from_trip_id"),
            (2, "to_trip_id"),
        ], transfer_type
    complete = dict(
        transfer(2, from_stop=None, to_stop=None, transfer_type=4),
        from_trip_id="T1",
        to_trip_id="T2",
    )
    assert missing_in_transfers({"transfers.txt": [complete]}) == []


def test_a_complete_transfer_draws_nothing():
    assert missing_in_transfers({"transfers.txt": [transfer(2)]}) == []


def test_a_transfer_without_a_type_needs_both_stop_ids():
    rows = [transfer(2, from_stop=None, to_stop=None, transfer_type=None)]
    assert missing_in_transfers({"transfers.txt": rows}) == [
        (2, "from_stop_id"),
        (2, "to_stop_id"),
    ]
