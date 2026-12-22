"""Stages 2 to 4: read a table out of the archive, type its rows, and store them.

Split from `cli`, which owns the command line and the order the stages run in, when the two
together passed the file-size limit. The division is by responsibility: everything here is about
turning one file in the archive into rows in the store and notices about the attempt, and knows
nothing about arguments, reports or exit statuses.

`locations.geojson` is loaded by its own function rather than through the table path, mirroring
upstream's separate `GeoJsonFileLoader`: it is a @GtfsJson schema that the table generator skips.
"""

from __future__ import annotations

from collections.abc import Iterator

from gtfs_validator.cleanbatches import CleanBatch, StoredColumns
from gtfs_validator.container import GEOJSON_FILE
from gtfs_validator.csvparse import parse_table
from gtfs_validator.error_ids import AppError, CarriedFailure, ErrorIds
from gtfs_validator.geojson import UnreadableGeoJson
from gtfs_validator.geojson import parse as parse_geojson
from gtfs_validator.geojson.constants import FEATURE_SCHEMA
from gtfs_validator.geojson.decoding import storable
from gtfs_validator.javaio import JavaStreamError
from gtfs_validator.notices import Notice, NoticeContainer, Severity
from gtfs_validator.schema import Presence, TableSchema
from gtfs_validator.store import ROW_NUMBER_COLUMN, FeedStore
from gtfs_validator.table_status import TableLoad, TableStatus
from gtfs_validator.typing_columns import SchemaTyper
from gtfs_validator.typing_stage import type_row


def _system_error(system_errors: NoticeContainer, filename: str, exc: Exception) -> None:
    """runtime_exception_in_loader_error, with upstream's three context fields.

    RuntimeExceptionInLoaderError carries filename, the exception's class name
    and its message; dropping the class name loses the only field that says what
    went wrong when the message is empty.

    An AppError reports through to_log_line rather than str, so the stable error
    ID and its structured context survive into the message. That is what the
    registry in error_ids.py is for, and E_TYPE_001 was reaching the report
    without its ID until this was fixed. The ID goes inside the message rather
    than into a fourth key so the notice's shape stays upstream's.
    """
    if isinstance(exc, CarriedFailure):
        # A worker pre-rendered both fields; see error_ids.carry.
        name, message = exc.class_name, exc.message
    else:
        name = type(exc).__name__
        message = exc.to_log_line() if isinstance(exc, AppError) else str(exc)
    system_errors.add(
        Notice(
            "runtime_exception_in_loader_error",
            Severity.ERROR,
            {
                "filename": filename,
                "exception": name,
                "message": message,
            },
        )
    )


def is_unopenable_member(exc: Exception) -> bool:
    if isinstance(exc, CarriedFailure):
        return exc.message.startswith(f"[{ErrorIds.FEED_MEMBER_UNOPENABLE}]")
    return isinstance(exc, AppError) and exc.id is ErrorIds.FEED_MEMBER_UNOPENABLE


def abort_loading(failed: list[str]) -> AppError:
    return AppError(
        ErrorIds.FEED_LOADING_ABORTED, f"Could not load {', '.join(failed)}", {"files": failed}
    )


def is_aborted_loading(exc: Exception) -> bool:
    return isinstance(exc, AppError) and exc.id is ErrorIds.FEED_LOADING_ABORTED


def _required_columns(schema: TableSchema) -> tuple[str, ...]:
    """Columns whose absence draws missing_required_column.

    Two things count: a field declared @Required, and a field marked
    @RequiredColumn (transfers.transfer_type, rider_categories.is_default_fare_category)
    whose header must exist even though its values may be empty. Selecting only
    the first misses the required-column notice for the second.
    """
    return tuple(
        field.name
        for field in schema.fields
        if field.presence is Presence.REQUIRED or field.required_column
    )


def _typed_rows(
    schema: TableSchema,
    rows: Iterator[dict | CleanBatch],
    notices: NoticeContainer,
    country_code: str,
    load: TableLoad,
) -> Iterator[dict | StoredColumns]:
    """Type each row, dropping the ones that failed and recording that they did.

    A dropped row is not merely skipped: upstream marks the whole table
    UNPARSABLE_ROWS, which suppresses its key indices entirely. See table_status.
    """
    for row in rows:
        if isinstance(row, CleanBatch):
            yield row.stored
            continue
        typed = type_row(schema, row, notices, country_code)
        if typed is None:
            load.fail(TableStatus.UNPARSABLE_ROWS)
            continue
        yield typed


# Deliberately empty, and a test asserts it stays that way.
#
# An absent recommended *column* is reported per row as missing_recommended_field by
# stage 3, which is what upstream does. `missing_recommended_column` itself is
# declared in upstream's deprecated package and constructed nowhere, so populating
# this map would make us emit a notice the jar cannot: a divergence introduced by a
# data change rather than a code change.
RECOMMENDED_COLUMNS: dict[str, tuple[str, ...]] = {}


NULL_ENTRY_STREAM_MESSAGE = 'Cannot invoke "java.io.InputStream.read()" because "this.in" is null'


def _unreadable_table(filename: str, notices: NoticeContainer) -> TableLoad:
    notices.add(
        Notice(
            "csv_parsing_failed",
            Severity.ERROR,
            {
                "filename": filename,
                "charIndex": 0,
                "columnIndex": -1,
                "lineIndex": -1,
                "message": NULL_ENTRY_STREAM_MESSAGE,
                "parsedContent": "",
            },
        )
    )
    load = TableLoad()
    load.fail(TableStatus.INVALID_HEADERS)
    return load


def _load_table(
    feed,
    schema: TableSchema,
    store: FeedStore,
    notices: NoticeContainer,
    country_code: str,
) -> TableLoad:
    """Stream one table through parse, typing and storage without buffering it."""
    if not feed.is_readable(schema.filename):
        return _unreadable_table(schema.filename, notices)
    load = TableLoad()
    store.create_table(schema)
    rows = parse_table(
        feed,
        schema.filename,
        notices,
        required_columns=_required_columns(schema),
        recommended_columns=RECOMMENDED_COLUMNS.get(schema.filename, ()),
        known_columns=schema.column_names,
        load=load,
        max_chars_per_column=schema.max_chars_per_column,
        header_typer=SchemaTyper(schema, country_code),
    )
    stored = _CountedRows(_typed_rows(schema, rows, notices, country_code, load))
    store.insert_rows(schema, stored)
    empty = _empty_required_notice(schema, stored.count, load)
    if empty is not None:
        notices.add(empty)
    return load


def _empty_required_notice(
    schema: TableSchema, stored_count: int, load: TableLoad
) -> Notice | None:
    if stored_count == 0 and load.is_indexable and schema.presence is Presence.REQUIRED:
        return Notice("empty_required_file", Severity.ERROR, {"filename": schema.filename})
    return None


class _CountedRows:
    def __init__(self, rows: Iterator[dict | StoredColumns]) -> None:
        self._rows = rows
        self.count = 0

    def __iter__(self) -> Iterator[dict | StoredColumns]:
        for row in self._rows:
            self.count += len(row.row_numbers) if isinstance(row, StoredColumns) else 1
            yield row


def _unreadable_json(failure: JavaStreamError) -> Notice:
    reason = failure.java_class
    if failure.java_message is not None:
        reason = f"{reason}: {failure.java_message}"
    return Notice("malformed_json", Severity.ERROR, {"filename": GEOJSON_FILE, "message": reason})


def _load_geojson(feed: object, notices: NoticeContainer, store: FeedStore) -> TableLoad:
    """Parse locations.geojson, storing its features and reporting its load status.

    The features are stored now that a rule reads them: `duplicate_geography_id` compares feature
    ids against stops.txt and location_groups.txt. Their shape is declared in
    geojson.constants.FEATURE_SCHEMA rather than generated, because locations.geojson is a
    @GtfsJson schema that the table generator skips.

    The status matters on its own too: it is what suppresses missing_required_file for stops.txt.
    """
    load = TableLoad()
    # Listed but unreadable, which only a mac-wrapped zip produces. Upstream's
    # GeoJsonFileLoader swallows the failure where CsvFileLoader reports it:
    # measured on probe `macgeo`, the jar's report names locations.geojson in its
    # file listing and says nothing else about it, with no system error either.
    if not feed.is_readable(GEOJSON_FILE):
        load.fail(TableStatus.UNPARSABLE_ROWS)
        return load
    try:
        with feed.open_table(GEOJSON_FILE) as raw:
            data = raw.read()
    except JavaStreamError as failure:
        if failure.is_io:
            notices.add(_unreadable_json(failure))
        load.fail(TableStatus.UNPARSABLE_ROWS)
        return load
    text = data.decode("utf-8-sig", errors="replace")
    # UnreadableGeoJson propagates: the caller turns it into a
    # runtime_exception_in_loader_error, which is what divergence 6 says we do where
    # upstream swallows the failure in a bare catch that only logs. The status is
    # set first so the table looks empty even though the load is also reported.
    store.create_table(FEATURE_SCHEMA)
    try:
        features = parse_geojson(text, notices, load)
    except UnreadableGeoJson:
        load.fail(TableStatus.UNPARSABLE_ROWS)
        raise
    load.columns = frozenset(FEATURE_SCHEMA.column_names)
    store.insert_rows(
        FEATURE_SCHEMA,
        (
            {
                **feature,
                "feature_id": storable(feature["feature_id"]),
                "geometry_type": storable(feature["geometry_type"]),
                ROW_NUMBER_COLUMN: feature["feature_index"],
            }
            for feature in features
        ),
    )
    return load
