from __future__ import annotations

from collections.abc import Iterable

from gtfs_validator.notices import Notice, NoticeContainer, Severity


def check_header(
    filename: str,
    header: list[str],
    notices: NoticeContainer,
    required_columns: Iterable[str],
    recommended_columns: Iterable[str],
    known_columns: Iterable[str],
) -> None:
    required = set(required_columns)
    recommended = set(recommended_columns)
    known = set(known_columns) or (required | recommended)

    seen: dict[str, int] = {}
    for position, name in enumerate(header):
        index = position + 1
        if name == "":
            notices.add(
                Notice(
                    "empty_column_name",
                    Severity.ERROR,
                    {"filename": filename, "index": index},
                )
            )
            continue
        if name in seen:
            notices.add(
                Notice(
                    "duplicated_column",
                    Severity.ERROR,
                    {
                        "filename": filename,
                        "fieldName": name,
                        "firstIndex": seen[name],
                        "secondIndex": index,
                    },
                )
            )
        else:
            seen[name] = index
        if known and name not in known:
            notices.add(
                Notice(
                    "unknown_column",
                    Severity.INFO,
                    {"filename": filename, "fieldName": name, "index": index},
                )
            )

    for name in sorted(required - seen.keys()):
        notices.add(
            Notice(
                "missing_required_column",
                Severity.ERROR,
                {"filename": filename, "fieldName": name},
            )
        )
    for name in sorted(recommended - seen.keys()):
        notices.add(
            Notice(
                "missing_recommended_column",
                Severity.WARNING,
                {"filename": filename, "fieldName": name},
            )
        )
