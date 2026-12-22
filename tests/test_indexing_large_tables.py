from __future__ import annotations

import random

import pytest

from gtfs_validator import indexing
from gtfs_validator.notices import NoticeContainer
from gtfs_validator.schema import load_schemas
from gtfs_validator.store import FeedStore

SCHEMAS = load_schemas()
KEYED_TABLES = [("stop_times.txt", "trip_id", "stop_sequence")]
KEYED_TABLES += [("shapes.txt", "shape_id", "shape_pt_sequence")]


def random_rows(rng, leading_column, sequence_column):
    leading_values = [f"K{number}" for number in range(rng.randint(1, 12))]
    if rng.random() < 0.3:
        leading_values += ["", None]
    sequences = [None, *range(rng.choice([3, 12, 40]))]
    return [
        {
            "_row_number": row_number,
            leading_column: rng.choice(leading_values),
            sequence_column: rng.choice(sequences),
        }
        for row_number in range(2, rng.randint(3, 40))
    ]


def duplicates(filename, rows):
    notices = NoticeContainer()
    with FeedStore.open() as store:
        store.create_table(SCHEMAS[filename])
        store.insert_rows(SCHEMAS[filename], rows)
        indexing.check_indexes(store, SCHEMAS, notices)
    return notices.in_order()


@pytest.mark.parametrize(("filename", "leading_column", "sequence_column"), KEYED_TABLES)
def test_narrowing_to_repeated_keys_finds_the_same_duplicates(
    monkeypatch, filename, leading_column, sequence_column
):
    silent = reported = with_unset_leading = 0
    for seed in range(150):
        rng = random.Random(seed)  # noqa: S311
        rows = random_rows(rng, leading_column, sequence_column)
        narrowed = duplicates(filename, rows)
        with monkeypatch.context() as patch:
            patch.setattr(indexing, "HOT_INDEXES", ())
            assert narrowed == duplicates(filename, rows), seed
        reported += bool(narrowed)
        silent += not narrowed
        with_unset_leading += any(row[leading_column] is None for row in rows)
    assert min(silent, reported, with_unset_leading) > 10


def test_an_unset_leading_value_still_collides_with_an_empty_one():
    rows = [
        {"_row_number": 2, "trip_id": "", "stop_sequence": 1},
        {"_row_number": 3, "trip_id": None, "stop_sequence": 1},
    ]
    assert [notice.context["newCsvRowNumber"] for notice in duplicates("stop_times.txt", rows)] == [
        3
    ]
