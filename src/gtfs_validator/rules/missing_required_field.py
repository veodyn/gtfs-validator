"""The rule-layer sources of `missing_required_field`.

Four validators emit it, so all four live here: one module per notice code, whatever the number of
upstream sources. The engine emits the same code from stage 3 for any field
the schema marks @Required, and neither field below is marked that way, so for these
the rule layer is the only source.

**TransferStopIdsConditionalValidator.** Both `transfers.from_stop_id` and
`to_stop_id` are `@ConditionallyRequired`, a documentation marker that suppresses the
engine's automatic check. An in-seat transfer needs neither id because the trips imply the stops.

**StopTimesGeographyIdPresenceValidator.** A stop time must name exactly one of
`stop_id`, `location_group_id` and `location_id`. Naming none reports `stop_id` as
missing; naming more than one is `forbidden_geography_id`, in its own module.
Measured: a stop time with none of the three reports `stop_id`.

**TransfersInSeatTransferTypeValidator.** An in-seat transfer, type 4 or 5, requires
`from_trip_id` and `to_trip_id`: the trips are how the transfer identifies which vehicle stays put.
This is the mirror of the stop-id branch above, which *skips* those types, and having only that half
was a gap for several cohorts. Found by a probe built for a different rule, which reported four
notices we did not.
"""

from __future__ import annotations

from collections.abc import Iterator

from gtfs_validator.context import Context
from gtfs_validator.notices import LoadPlace, LoadStage, Notice, Severity
from gtfs_validator.rules._shared import continuous_stopping, translation_routes, translations
from gtfs_validator.rules._shared.conditional_agency_id import (
    FARE_LEG_JOIN_RULES,
    rows_missing_stop_peer,
)
from gtfs_validator.rules._shared.transfer_min_time import (
    MIN_TRANSFER_TIME,
    rows_missing_min_transfer_time,
)
from gtfs_validator.rules.registry import file_rule

FILENAME = "transfers.txt"
STOP_TIMES = "stop_times.txt"
# A stop time must name exactly one of these.
GEOGRAPHY_FIELDS = ("stop_id", "location_group_id", "location_id")
# GtfsTransferType.IN_SEAT_TRANSFER_ALLOWED and IN_SEAT_TRANSFER_NOT_ALLOWED.
IN_SEAT_TYPES = (4, 5)
REQUIRED_IDS = ("from_stop_id", "to_stop_id")
# The mirror of REQUIRED_IDS: an in-seat transfer needs the trips instead.
REQUIRED_TRIP_IDS = ("from_trip_id", "to_trip_id")


def _missing(
    filename: str, row_number: int, field_name: str, stage: LoadStage | None = None
) -> Notice:
    return Notice(
        "missing_required_field",
        Severity.ERROR,
        {"filename": filename, "csvRowNumber": row_number, "fieldName": field_name},
        None if stage is None else LoadPlace(filename, stage),
    )


@file_rule(code="missing_required_field", severity=Severity.ERROR)
def check(feed, ctx: Context) -> Iterator[Notice]:
    yield from _min_transfer_time(feed)
    yield from _transfer_stop_ids(feed)
    yield from _stop_time_geography(feed)
    yield from _fare_leg_join_stops(feed)
    yield from _in_seat_trip_ids(feed)
    yield from _translations(feed)
    yield from _trip_shape_ids(feed)


def _trip_shape_ids(feed) -> Iterator[Notice]:
    for row_number in continuous_stopping.shapeless_continuous_trip_rows(feed):
        yield _missing(continuous_stopping.TRIPS, row_number, "shape_id")


def _fare_leg_join_stops(feed) -> Iterator[Notice]:
    """FareLegJoinRuleValidator: naming one stop end obliges the other.

    The fifth source of this code, found by sweeping every code in the manifest for upstream
    emitters rather than only checking new ones. The dispatcher above listed four and read like a
    complete set, which is the same shape that hid two sources of missing_recommended_field.
    """
    for row, absent in rows_missing_stop_peer(feed):
        yield Notice(
            "missing_required_field",
            Severity.ERROR,
            {
                "filename": FARE_LEG_JOIN_RULES,
                "csvRowNumber": row["_row_number"],
                "fieldName": absent,
            },
        )


def _min_transfer_time(feed) -> Iterator[Notice]:
    for row in rows_missing_min_transfer_time(feed):
        yield _missing(FILENAME, row["_row_number"], MIN_TRANSFER_TIME, LoadStage.ENTITY)


def _transfer_stop_ids(feed) -> Iterator[Notice]:
    if feed.dependency_failed(FILENAME):
        return
    for row in feed.rows(FILENAME):
        if row.get("transfer_type") in IN_SEAT_TYPES:
            continue
        for field in REQUIRED_IDS:
            if row.get(field) is None:
                yield _missing(FILENAME, row["_row_number"], field, LoadStage.TABLE)


def _stop_time_geography(feed) -> Iterator[Notice]:
    for row in _stop_times_naming_no_geography(feed):
        yield _missing(STOP_TIMES, row["_row_number"], "stop_id", LoadStage.ENTITY)


def _stop_times_naming_no_geography(feed) -> Iterator[dict]:
    if not any(feed.has_column(STOP_TIMES, field) for field in GEOGRAPHY_FIELDS):
        return iter(())
    if feed.dependency_failed(STOP_TIMES):
        return _clean_rows_of_failed_stop_times_naming_no_geography(feed)
    return feed.rows_where_all_null(STOP_TIMES, GEOGRAPHY_FIELDS)


def _clean_rows_of_failed_stop_times_naming_no_geography(feed) -> Iterator[dict]:
    for row in feed.entity_rows(STOP_TIMES):
        if all(row.get(field) is None for field in GEOGRAPHY_FIELDS):
            yield row


def _in_seat_trip_ids(feed) -> Iterator[Notice]:
    """Both trip ids, for a transfer whose type says the passenger stays seated.

    A row with no transfer_type is skipped, as upstream's `hasTransferType` gate does, so a blank
    type is not read as 0.
    """
    if any(feed.dependency_failed(name) for name in ("stops.txt", STOP_TIMES, FILENAME)):
        return
    for row in feed.rows(FILENAME):
        if row.get("transfer_type") not in IN_SEAT_TYPES:
            continue
        for field in REQUIRED_TRIP_IDS:
            if row.get(field) is None:
                yield _missing(FILENAME, row["_row_number"], field)


def _translations(feed) -> Iterator[Notice]:
    for row in translation_routes.reference_rows(feed, translations.rows_of(feed)):
        keys = translations.key_columns(translations.parent_filename(row))
        # Upstream joins the two checks with `||`, so a record_id whose presence is wrong
        # stops the row before record_sub_id is looked at. Checking both independently
        # reported three notices where the jar reports two.
        for field, expected in translations.presence_checks(keys):
            if (row.get(field) is not None) == expected:
                continue
            if expected:
                yield _missing(translations.FILENAME, row["_row_number"], field)
            break
