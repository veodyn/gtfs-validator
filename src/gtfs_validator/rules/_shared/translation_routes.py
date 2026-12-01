from __future__ import annotations

from gtfs_validator.rules._shared import translations
from gtfs_validator.schema import FieldType, load_schemas

STRING_GETTER_TYPES = frozenset(
    {FieldType.TEXT, FieldType.ID, FieldType.URL, FieldType.EMAIL, FieldType.PHONE_NUMBER}
)


def names_a_present_table(feed, row: dict) -> bool:
    parent = translations.parent_filename(row)
    return translations.key_columns(parent) is not None and not feed.is_missing(parent)


def names_a_parent_column(row: dict) -> bool:
    schema = load_schemas()[translations.parent_filename(row)]
    return schema.field(row.get(translations.FIELD_NAME) or "") is not None


def reaches_record_checks(feed, row: dict) -> bool:
    return names_a_present_table(feed, row) and names_a_parent_column(row)


def unknown_field_name_rows(feed, rows: list[dict]) -> list[dict]:
    return [
        row for row in rows if names_a_present_table(feed, row) and not names_a_parent_column(row)
    ]


def reference_rows(feed, rows: list[dict]) -> list[dict]:
    return [
        row
        for row in rows
        if row.get(translations.FIELD_VALUE) is None and reaches_record_checks(feed, row)
    ]


def _compared_column(row: dict) -> tuple[str, str] | None:
    parent = translations.parent_filename(row)
    column = row.get(translations.FIELD_NAME) or ""
    field = load_schemas()[parent].field(column)
    return (parent, column) if field.type in STRING_GETTER_TYPES else None


EMPTY_GETTER_VALUE = ""


def _values_found(feed, parent: str, column: str, wanted: set[str]) -> set[str]:
    found: set[str] = set()
    rows_with_a_value = 0
    for value, count in feed.group_counts(parent, column):
        rows_with_a_value += count
        if value in wanted:
            found.add(value)
    if EMPTY_GETTER_VALUE in wanted and _has_rows_beyond(feed, parent, rows_with_a_value):
        found.add(EMPTY_GETTER_VALUE)
    return found


def _has_rows_beyond(feed, parent: str, count: int) -> bool:
    return any(index >= count for index, _ in enumerate(feed.rows(parent)))


def unknown_field_value_rows(feed, rows: list[dict]) -> list[dict]:
    candidates: list[tuple[dict, tuple[str, str]]] = []
    wanted: dict[tuple[str, str], set[str]] = {}
    for row in rows:
        if row.get(translations.FIELD_VALUE) is None or not reaches_record_checks(feed, row):
            continue
        compared = _compared_column(row)
        if compared is None:
            continue
        candidates.append((row, compared))
        wanted.setdefault(compared, set()).add(row[translations.FIELD_VALUE])
    found = {
        compared: _values_found(feed, *compared, values) for compared, values in wanted.items()
    }
    return [
        row for row, compared in candidates if row[translations.FIELD_VALUE] not in found[compared]
    ]
