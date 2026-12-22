from __future__ import annotations

from dataclasses import replace

import pytest

from batchedload import (
    STOP_TIMES,
    load_both_ways,
    quoted,
    stop_time,
    table_text,
)
from gtfs_validator import cleanbatches, csvparse, rememberedcells
from gtfs_validator.columncap import UNLIMITED
from gtfs_validator.schema import FieldType, load_schemas
from gtfs_validator.typing_columns import SchemaTyper

ROWS = 14
FAULTY_ROW = 7
FIRST_ROW = 2


def _rows(**fault: str) -> list[str]:
    return [stop_time(n, **(fault if n == FAULTY_ROW else {})) for n in range(FIRST_ROW, ROWS)]


def _with_line(line: str) -> list[str]:
    return [line if n == FAULTY_ROW else stop_time(n) for n in range(FIRST_ROW, ROWS)]


@pytest.mark.parametrize("end", ["\n", "\r\n"])
@pytest.mark.parametrize("quoting", [str, quoted, lambda line: '"T1"' + line[2:]])
def test_clean_rows_are_stored_in_batches(monkeypatch, end, quoting):
    text = table_text([quoting(line) for line in _rows()], end=end)
    outcome = load_both_ways(monkeypatch, text)
    assert len(outcome.rows) == ROWS - FIRST_ROW
    assert outcome.notices == []
    assert {2, 3, 4} <= outcome.rows_in_batches


@pytest.mark.parametrize(
    "fault",
    [
        {"stop_sequence": "x"},
        {"stop_sequence": "-1"},
        {"trip_id": ""},
        {"stop_id": "é"},
        {"stop_id": '" S1"'},
        {"stop_id": '" "'},
        {"departure_time": "25:61:00"},
        {"arrival_time": "09:00:00", "departure_time": "08:00:00"},
        {"stop_id": 'a"b'},
        {"stop_id": '"a""b"'},
        {"stop_id": '"a\nb"'},
        {"stop_id": '"a" '},
        {"stop_id": ' "a"'},
        {"stop_id": "a\rb"},
        {"stop_id": "a,b"},
        {"stop_id": ' "a\n'},
    ],
)
@pytest.mark.parametrize("quoting", [str, lambda line: '"T1"' + line[2:]])
def test_a_faulty_row_is_left_to_the_row_by_row_path(monkeypatch, fault, quoting):
    lines = [quoting(line) if n != FAULTY_ROW else line for n, line in enumerate(_rows(**fault), 2)]
    outcome = load_both_ways(monkeypatch, table_text(lines))
    assert outcome.rows_in_batches
    assert FAULTY_ROW not in outcome.rows_in_batches


@pytest.mark.parametrize("position", range(FIRST_ROW, ROWS))
@pytest.mark.parametrize("line", ["", " ", ",", "x", '""', stop_time(1) + ",9", "\r", 'x"a","b"'])
def test_a_misshapen_line_at_any_place_in_a_batch_changes_nothing(monkeypatch, position, line):
    lines = [line if n == position else stop_time(n) for n in range(FIRST_ROW, ROWS)]
    outcome = load_both_ways(monkeypatch, table_text(lines))
    assert position not in outcome.rows_in_batches


@pytest.mark.parametrize(
    "line",
    [
        'x"T1","08:00:00","08:00:00","S1","1"',
        '"T1","08:00:00","08:00:00","S1"',
        '"T1","08:00:00","08:00:00","S1","1","2"',
        '"T1","08:00:00","08:00:00","S1""1"',
        '"T1","08:00:00","08:00:00"\n"S1","1"',
        '"T1","08:00:00","08:00:00","S1","1"x',
    ],
)
def test_a_misshapen_quoted_line_changes_nothing(monkeypatch, line):
    lines = [line if n == FAULTY_ROW else quoted(stop_time(n)) for n in range(FIRST_ROW, ROWS)]
    outcome = load_both_ways(monkeypatch, table_text(lines))
    assert FAULTY_ROW not in outcome.rows_in_batches


def test_padding_outside_quotes_is_trimmed_as_before(monkeypatch):
    outcome = load_both_ways(monkeypatch, table_text(_rows(stop_id=" S9 ", trip_id=" T1")))
    assert outcome.notices == []


def test_padding_in_an_undeclared_column_does_not_stop_a_batch(monkeypatch):
    lines = [stop_time(n) + ", x " for n in range(FIRST_ROW, ROWS)]
    header = "trip_id,arrival_time,departure_time,stop_id,stop_sequence,colour"
    outcome = load_both_ways(monkeypatch, table_text(lines, header))
    assert outcome.codes() == ["unknown_column"]
    assert FIRST_ROW in outcome.rows_in_batches


def test_equal_ends_of_a_range_are_judged_by_the_schema(monkeypatch):
    equal = {"arrival_time": "08:00:00", "departure_time": "08:00:00"}
    outcome = load_both_ways(monkeypatch, table_text(_rows(**equal)))
    assert outcome.notices == []
    header = "trip_id,start_time,end_time,headway_secs"
    lines = [f"T1,08:00:00,{'08' if n == FAULTY_ROW else '09'}:00:00,60" for n in range(2, ROWS)]
    outcome = load_both_ways(monkeypatch, table_text(lines, header), "frequencies.txt")
    assert outcome.codes() == ["start_and_end_range_equal"]
    assert FIRST_ROW in outcome.rows_in_batches


def test_an_undeclared_recommended_column_keeps_a_table_row_by_row(monkeypatch):
    lines = [f"T{n},R1,WEEK" for n in range(FIRST_ROW, ROWS)]
    outcome = load_both_ways(
        monkeypatch, table_text(lines, "trip_id,route_id,service_id"), "trips.txt"
    )
    assert outcome.codes() == ["missing_recommended_field"] * len(lines)
    assert not outcome.rows_in_batches


def test_a_mixed_case_warning_keeps_its_row_out_of_a_batch(monkeypatch):
    lines = [f"T{n},R1,WEEK,{'CITY HALL' if n == 7 else 'City Hall'}" for n in range(2, ROWS)]
    header = "trip_id,route_id,service_id,trip_headsign"
    outcome = load_both_ways(monkeypatch, table_text(lines, header), "trips.txt")
    assert outcome.codes() == ["mixed_case_recommended_field"]
    assert outcome.rows_in_batches


def test_currency_amounts_are_checked_row_by_row(monkeypatch):
    lines = [f"P{n},{'1.5' if n == FAULTY_ROW else '1.50'},USD" for n in range(FIRST_ROW, ROWS)]
    header = "fare_product_id,amount,currency"
    outcome = load_both_ways(monkeypatch, table_text(lines, header), "fare_products.txt")
    assert outcome.codes() == ["invalid_currency_amount"]
    assert not outcome.rows_in_batches


def test_a_single_column_table_is_loaded_row_by_row(monkeypatch):
    lines = ["" if n == FAULTY_ROW else f"A{n}" for n in range(FIRST_ROW, ROWS)]
    schema = replace(load_schemas()["areas.txt"], max_chars_per_column=4096)
    outcome = load_both_ways(monkeypatch, table_text(lines, "area_id"), schema=schema)
    assert not outcome.rows_in_batches


def test_a_table_without_a_column_cap_is_loaded_row_by_row(monkeypatch):
    lines = [f"A{n},Name" for n in range(FIRST_ROW, ROWS)]
    outcome = load_both_ways(monkeypatch, table_text(lines, "area_id,area_name"), "areas.txt")
    assert load_schemas()["areas.txt"].max_chars_per_column == UNLIMITED
    assert not outcome.rows_in_batches


@pytest.mark.parametrize("wide_note", ["x" * 31, "😀" * 16])
def test_a_line_that_may_pass_the_column_cap_is_left_to_the_scanner(monkeypatch, wide_note):
    notes = [wide_note if n == FAULTY_ROW else "S" for n in range(FIRST_ROW, ROWS)]
    text = table_text([f"A,S,{note}" for note in notes], "area_id,stop_id,note")
    outcome = load_both_ways(monkeypatch, text, "stop_areas.txt", cap=30)
    assert outcome.codes() == ["unknown_column", "csv_parsing_failed"]
    assert FIRST_ROW in outcome.rows_in_batches


@pytest.mark.parametrize("limit", range(FIRST_ROW, ROWS + 1))
def test_the_row_number_limit_falls_on_the_same_row(monkeypatch, limit):
    monkeypatch.setattr(cleanbatches, "MAX_ROW_NUMBER", limit)
    monkeypatch.setattr(csvparse, "MAX_ROW_NUMBER", limit)
    outcome = load_both_ways(monkeypatch, table_text(_rows()))
    assert outcome.codes() == (["too_many_rows"] if limit < ROWS - 1 else [])


@pytest.mark.parametrize("remembered", [1, 2, 1000])
def test_the_number_of_remembered_cells_is_bounded(monkeypatch, remembered):
    monkeypatch.setattr(rememberedcells, "MAX_REMEMBERED_CELLS", remembered)
    cells = rememberedcells.RememberedCells(lambda raw, *_: int(raw), FieldType.INTEGER)
    assert cells.stored(["1", "2", "1", "3", "3"]) == [1, 2, 1, 3, 3]
    assert len(cells) <= remembered


def test_a_cell_that_raises_is_left_to_the_row_by_row_path():
    def raises(*_):
        raise ValueError("unparsable")

    cells = rememberedcells.RememberedCells(raises, FieldType.INTEGER)
    with pytest.raises(rememberedcells.NeedsRowByRow):
        cells.stored(["1"])


def test_a_range_over_values_stored_as_text_is_never_batched():
    schema = load_schemas()[STOP_TIMES]
    header = [field.name for field in schema.fields]
    as_text = tuple(
        replace(field, type=FieldType.DECIMAL) if field.name == "arrival_time" else field
        for field in schema.fields
    )
    assert SchemaTyper(schema, "").for_header(header) is not None
    assert SchemaTyper(replace(schema, fields=as_text), "").for_header(header) is None


def test_every_declared_range_is_over_values_that_order_as_stored():
    for schema in load_schemas().values():
        types = {field.name: field.type for field in schema.fields}
        for field in schema.fields:
            if field.end_range:
                assert {field.type, types[field.end_range[0]]} <= {FieldType.TIME, FieldType.DATE}


def test_batches_shrink_after_a_fault_and_grow_back(monkeypatch):
    lines = [stop_time(n % 60, trip_id="" if n == 1 else "T1") for n in range(100)]
    outcome = load_both_ways(monkeypatch, table_text(lines), batch_lines=16, faulty_batch_lines=4)
    assert outcome.offered_lines[:5] == [16, 4, 6, 9, 13]


def test_attempts_become_rarer_while_every_batch_is_faulty(monkeypatch):
    lines = [stop_time(n % 60, trip_id="") for n in range(400)]
    outcome = load_both_ways(monkeypatch, table_text(lines))
    assert not outcome.rows_in_batches
    assert len(outcome.offered_lines) < 10
