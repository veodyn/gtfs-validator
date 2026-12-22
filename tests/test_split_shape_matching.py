from __future__ import annotations

import json

import pytest

from gtfs_validator.cli import main
from gtfs_validator.notices import NoticeContainer
from gtfs_validator.rules import parallel_runner
from gtfs_validator.rules._shared import shape_points, stop_to_shape_problems
from gtfs_validator.rules.feedview import FeedView
from gtfs_validator.rules.parallel_partition import (
    SHAPE_MATCHING_RULES,
    contiguous_slices,
    piece_count,
    rule_units,
)
from gtfs_validator.rules.registry import file_rules, load_rules
from gtfs_validator.rules.runner import run_rules
from gtfs_validator.summary import normalise
from manyshapesfeed import CTX, KINDS, many_shapes_tables, stored_feed, write_tables

TIGHT_CAPS = (200_000, 7, 5)
TIGHT_TOTAL_CAPS = (3, 2_000, 1_000)
LOOSE_CAPS = (200_000, 2_000, 1_000)
TOO_FAR_CODE = "stop_too_far_from_shape"


@pytest.fixture(scope="module")
def stored(tmp_path_factory):
    kinds = ["silent"] * 6 + [KINDS[number % len(KINDS)] for number in range(40)]
    return stored_feed(tmp_path_factory.mktemp("many"), many_shapes_tables(kinds))


@pytest.fixture
def splits_any_feed(monkeypatch):
    monkeypatch.setattr(parallel_runner, "_SPLIT_THRESHOLD_ROWS", 1)


def shape_order(stored):
    store = parallel_runner._open_readonly(str(stored.path), stored.loads)
    try:
        return shape_points.shape_order(FeedView(store, stored.loads, stored.present))
    finally:
        store.close()


def worked(stored, caps, shape_ids=None):
    return parallel_runner._file_worker(
        str(stored.path),
        list(SHAPE_MATCHING_RULES),
        stored.loads,
        stored.present,
        CTX,
        caps,
        shape_ids,
    )


def rejoined(stored, caps, slices):
    return parallel_runner._merged_by_code([worked(stored, caps, ids) for ids in slices])


def comparable(outcome):
    if isinstance(outcome, NoticeContainer):
        return (outcome.in_order(), outcome._counts, outcome._retained, outcome.has_warnings())
    return outcome if isinstance(outcome, str) else (outcome.class_name, outcome.message)


def assert_same_outcomes(actual, expected):
    assert {code: comparable(outcome) for code, outcome in actual.items()} == {
        code: comparable(outcome) for code, outcome in expected.items()
    }


def file_tasks(stored, workers=3):
    load_rules()
    units = rule_units([spec.code for spec in file_rules()])
    return units, parallel_runner._file_tasks(
        stored.path, units, stored.loads, stored.present, workers
    )


@pytest.mark.parametrize("caps", [LOOSE_CAPS, TIGHT_CAPS, TIGHT_TOTAL_CAPS])
@pytest.mark.parametrize("pieces", [2, 3, 7, 46])
def test_rejoined_pieces_equal_the_whole_walk_under_any_cap(stored, caps, pieces):
    whole = worked(stored, caps)
    assert all(whole[code].count_for(f"{code}1") > 7 for code in SHAPE_MATCHING_RULES)
    assert_same_outcomes(
        rejoined(stored, caps, contiguous_slices(shape_order(stored), pieces)), whole
    )


def test_the_earliest_failing_shape_names_the_failure_of_all_four_rules(stored, monkeypatch):
    order = shape_order(stored)
    failing = {order[20], order[35]}
    real = stop_to_shape_problems._trips_for_shape

    def failing_trips(feed, shape_id):
        if shape_id in failing:
            raise ValueError(shape_id)
        yield from real(feed, shape_id)

    monkeypatch.setattr(stop_to_shape_problems, "_trips_for_shape", failing_trips)
    whole = worked(stored, LOOSE_CAPS)
    assert {comparable(outcome) for outcome in whole.values()} == {("ValueError", order[20])}
    assert_same_outcomes(rejoined(stored, LOOSE_CAPS, contiguous_slices(order, 5)), whole)


def test_a_failed_dependency_skips_all_four_rules_in_every_piece(tmp_path):
    tables = many_shapes_tables(KINDS)
    tables["trips.txt"].append("short")
    stored = stored_feed(tmp_path, tables)
    whole = worked(stored, LOOSE_CAPS)
    assert set(whole.values()) == {"skipped"}
    assert rejoined(stored, LOOSE_CAPS, contiguous_slices(shape_order(stored), 2)) == whole


def test_a_large_feed_deals_its_shapes_in_order_behind_the_slowest_other_unit(
    stored, splits_any_feed
):
    units, tasks = file_tasks(stored)
    pieces = [task for task in tasks if task.shape_ids is not None]
    assert tasks[1:7] == pieces
    assert "fast_travel_between_consecutive_stops" in tasks[0].codes
    assert all(set(task.codes) == set(SHAPE_MATCHING_RULES) for task in pieces)
    assert [shape_id for task in pieces for shape_id in task.shape_ids] == shape_order(stored)
    assert [task.codes for task in tasks if task.shape_ids is None] == [
        unit for unit in units if set(unit) != set(SHAPE_MATCHING_RULES)
    ]


def assert_dealt_whole(stored):
    units, tasks = file_tasks(stored)
    assert tasks == [(unit, None) for unit in units]


def test_a_small_feed_keeps_one_unit(stored):
    assert_dealt_whole(stored)


@pytest.mark.parametrize("broken", [None, "shapes.txt"])
def test_a_feed_whose_shapes_cannot_be_dealt_keeps_one_unit(tmp_path, splits_any_feed, broken):
    tables = many_shapes_tables(["far"] if broken is None else KINDS)
    if broken is not None:
        tables[broken].append("short")
    assert_dealt_whole(stored_feed(tmp_path, tables))


def test_a_failure_while_dealing_is_left_to_the_worker(stored, splits_any_feed, monkeypatch):
    def broken_order(feed):
        raise ValueError("no order")

    monkeypatch.setattr(shape_points, "shape_order", broken_order)
    assert_dealt_whole(stored)


@pytest.mark.parametrize("workers", [2, 3])
def test_a_split_run_equals_the_sequential_run(stored, splits_any_feed, workers):
    sequential, parallel = NoticeContainer(*TIGHT_CAPS), NoticeContainer(*TIGHT_CAPS)
    errors = NoticeContainer()
    store = parallel_runner._open_readonly(str(stored.path), stored.loads)
    try:
        run_rules(store, sequential, CTX, stored.loads, stored.present, errors)
    finally:
        store.close()
    parallel_runner.run_rules_parallel(
        stored.path, parallel, CTX, stored.loads, stored.present, errors, workers
    )
    assert comparable(parallel) == comparable(sequential)
    assert errors.in_order() == ()


@pytest.mark.parametrize("extra_trip_row", [None, "short"])
def test_the_report_is_the_same_at_any_thread_count(tmp_path, splits_any_feed, extra_trip_row):
    tables = many_shapes_tables(KINDS * 3, patterns_per_shape=2)
    if extra_trip_row is not None:
        tables["trips.txt"].append(extra_trip_row)
    archive = tmp_path / "feed.zip"
    write_tables(archive, tables)
    reports = []
    for threads in ("1", "3"):
        out = tmp_path / threads
        assert main(["-i", str(archive), "-o", str(out), "-d", "2026-07-27", "-t", threads]) == 0
        report = normalise(json.loads((out / "report.json").read_text()))
        for varying in ("threads", "outputDirectory"):
            report["summary"].pop(varying, None)
        reports.append((json.dumps(report), (out / "system_errors.json").read_text()))
    assert reports[0] == reports[1]
    assert (TOO_FAR_CODE in reports[0][0]) is (extra_trip_row is None)


@pytest.mark.parametrize(
    ("rows", "workers", "pieces"), [(99, 6, 1), (100, 6, 2), (450, 6, 4), (10_000, 6, 12)]
)
def test_pieces_grow_with_the_rows_up_to_two_per_worker(rows, workers, pieces):
    assert piece_count(rows, workers, 100) == pieces


@pytest.mark.parametrize("pieces", [1, 2, 3, 10, 11])
def test_slices_cover_the_items_in_order_and_differ_by_at_most_one(pieces):
    items = list(range(10))
    slices = contiguous_slices(items, pieces)
    assert [item for piece in slices for item in piece] == items
    sizes = {len(piece) for piece in slices}
    assert min(sizes) > 0
    assert max(sizes) - min(sizes) <= 1
