from __future__ import annotations

import pytest

from gtfs_validator.htmlreport import field_value
from gtfs_validator.report import dumps_json


@pytest.mark.parametrize(
    ("value", "gson"),
    [
        (1e-07, "1.0E-7"),
        (0.0001, "1.0E-4"),
        (0.001, "0.001"),
        (0.5, "0.5"),
        (7.0, "7.0"),
        (9999999.5, "9999999.5"),
        (1e7, "1.0E7"),
        (12345678.9, "1.23456789E7"),
        (-2.5e-10, "-2.5E-10"),
    ],
)
def test_a_double_reaches_report_json_as_gson_writes_it(value, gson):
    assert dumps_json({"x": value}) == f'{{"x":{gson}}}'
    assert dumps_json({"x": [value]}, pretty=True) == f'{{\n  "x": [\n    {gson}\n  ]\n}}'


def test_an_integer_is_left_alone():
    assert dumps_json({"x": 10000000}) == '{"x":10000000}'


def test_the_page_renders_a_context_value_as_gson_compact_json():
    assert field_value([41.71, -74.01]) == "[41.71,-74.01]"
    assert field_value(1e-07) == "1.0E-7"
    assert field_value("stops.txt") == "&quot;stops.txt&quot;"
