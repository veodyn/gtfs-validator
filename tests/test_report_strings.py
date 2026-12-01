from __future__ import annotations

from gtfs_validator.htmlreport import field_value
from gtfs_validator.report import dumps_json

TRICKY = " A=B&C<D>E'F é例\u2028G\u2029H\U0001f600 "
GSON_HTML_SAFE = (
    '" A\\u003dB\\u0026C\\u003cD\\u003eE\\u0027F é例\\u2028G\\u2029H\U0001f600 "'
)


def test_report_json_escapes_strings_the_way_gsons_html_safe_writer_does():
    assert dumps_json({"fieldValue": TRICKY}) == f'{{"fieldValue":{GSON_HTML_SAFE}}}'
    assert dumps_json({"fieldValue": TRICKY}, pretty=True) == (
        f'{{\n  "fieldValue": {GSON_HTML_SAFE}\n}}'
    )


def test_a_key_is_escaped_like_any_other_string():
    assert dumps_json({"a=b": 1}) == '{"a\\u003db":1}'


def test_the_page_escapes_only_the_line_and_paragraph_separators():
    assert field_value("A=B\u2028C") == "&quot;A=B\\u2028C&quot;"
