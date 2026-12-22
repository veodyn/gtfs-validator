from __future__ import annotations

import pytest

from gtfs_validator.schema import load_schemas
from gtfs_validator.store import FeedStore

STOP_TIMES = "stop_times.txt"
HEADER = ("trip_id", "stop_id", "stop_sequence", "location_id", "arrival_time", "departure_time")


def _stop_time(row_number: int, trip_id: str | None, **values) -> dict:
    return {"_row_number": row_number, "trip_id": trip_id, **values}


@pytest.fixture
def store():
    schema = load_schemas()[STOP_TIMES]
    with FeedStore.open() as feed_store:
        feed_store.create_table(schema)
        feed_store.insert_rows(
            schema,
            [
                _stop_time(5, "T2", stop_id="S1", stop_sequence=1),
                _stop_time(2, "T1", stop_id="S1", stop_sequence=1, arrival_time=60),
                _stop_time(3, "T1", location_id="L1", stop_sequence=2, departure_time=90),
                _stop_time(4, None, stop_id="", stop_sequence=3),
            ],
        )
        yield feed_store


READS = {
    "rows": lambda store: list(store.rows(STOP_TIMES)),
    "rows_in_range": lambda store: list(store.rows_in_range(STOP_TIMES, 3, 4)),
    "rows_where": lambda store: list(store.rows_where(STOP_TIMES, "trip_id", "T1")),
    "rows_for_keys": lambda store: store.rows_for_keys(STOP_TIMES, "trip_id", ["T1", "T2"]),
    "rows_grouped_by": lambda store: list(store.rows_grouped_by(STOP_TIMES, "trip_id")),
    "rows_where_any_set": lambda store: list(
        store.rows_where_any_set(STOP_TIMES, ("location_id", "stop_headsign"))
    ),
    "rows_where_all_null": lambda store: list(
        store.rows_where_all_null(STOP_TIMES, ("location_id", "stop_headsign"))
    ),
    "rows_at_group_max": lambda store: list(
        store.rows_at_group_max(STOP_TIMES, "trip_id", "stop_sequence")
    ),
}


@pytest.mark.parametrize("read", READS.values(), ids=READS.keys())
def test_declaring_the_header_leaves_every_read_identical(store, read):
    undeclared = read(store)
    store.declare_columns(STOP_TIMES, HEADER)
    assert read(store) == undeclared


def test_a_row_carries_columns_the_header_never_declared_as_none(store):
    store.declare_columns(STOP_TIMES, HEADER)
    row = next(store.rows(STOP_TIMES))
    assert list(row) == ["_row_number", *load_schemas()[STOP_TIMES].column_names]
    assert row["stop_headsign"] is None


def test_rows_come_back_in_file_order_whatever_order_they_went_in(store):
    assert [row["_row_number"] for row in store.rows(STOP_TIMES)] == [2, 3, 4, 5]


def test_any_row_wants_every_condition_on_one_row(store):
    assert store.any_row(STOP_TIMES)
    assert store.any_row(STOP_TIMES, ("trip_id", "location_id"), ("stop_id",))
    assert not store.any_row(STOP_TIMES, ("location_id", "arrival_time"))
    assert store.any_row(STOP_TIMES, ("stop_id",), ("trip_id",))
    assert not store.any_row("shapes.txt")


def test_any_row_answers_an_undeclared_column_without_a_query(store):
    store.declare_columns(STOP_TIMES, HEADER)
    statements: list[str] = []
    store._connection.set_trace_callback(statements.append)
    assert not store.any_row(STOP_TIMES, ("stop_headsign",))
    assert [statement for statement in statements if "SELECT" in statement] == []


def test_a_group_may_set_the_columns_across_its_rows(store):
    others = ("stop_id", "arrival_time", "departure_time")
    assert store.any_group_setting_all(STOP_TIMES, "trip_id", "location_id", others)
    assert not store.any_group_setting_all(
        STOP_TIMES, "trip_id", "location_id", (*others, "stop_headsign")
    )


def test_a_row_outside_every_group_does_not_complete_one():
    schema = load_schemas()[STOP_TIMES]
    with FeedStore.open() as feed_store:
        feed_store.create_table(schema)
        feed_store.insert_rows(
            schema,
            [
                _stop_time(2, "T1", location_id="L1"),
                _stop_time(3, "T2", stop_id="S1"),
                _stop_time(4, None, stop_id="S1", location_id="L1"),
            ],
        )
        assert not feed_store.any_group_setting_all(
            STOP_TIMES, "trip_id", "location_id", ("stop_id",)
        )


def test_distinct_counts_skip_empty_and_missing_values(store):
    assert store.count_distinct_non_empty(STOP_TIMES, "trip_id") == 2
    assert store.count_distinct_non_empty(STOP_TIMES, "stop_id") == 1
    assert store.count_distinct_non_empty("shapes.txt", "shape_id") == 0


def test_values_grouped_by_gives_the_wanted_columns_and_nulls_for_undeclared_ones(store):
    store.declare_columns(STOP_TIMES, ["trip_id", "stop_sequence", "arrival_time"])
    grouped = store.values_grouped_by(
        STOP_TIMES, "trip_id", ("arrival_time", "stop_id", "stop_sequence")
    )
    assert list(grouped) == [
        ("T1", [(60, None, 1), (None, None, 2)]),
        ("T2", [(None, None, 1)]),
    ]


def test_values_grouped_by_is_empty_for_a_table_never_loaded(store):
    assert list(store.values_grouped_by("trips.txt", "trip_id", ("route_id",))) == []
