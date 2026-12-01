# Upstream v8.0.1 -> v9.0.0

Generated 2026-12-01 by the upstream-watch skill. Upstream `v9.0.0` is
`ec14104c710e0fc3cafb5e3263dc65e3a63e1602`, released 2026-11-30.

The release ships every spec change that was pending here (transit#640, #658,
#660) plus transit#607 (`licenses.txt`, issue #12). Those entries leave
`upstream/pending-spec-changes.md` in this commit. #607 was never recorded as
pending because the release arrived before it was logged.

## Applied here

- `canonical_notices.json`, `table_schemas.json` regenerated at `v9.0.0`;
  `upstream/notice-origins-v9.0.0.json` written beside the v8.0.1 one.
  Re-running all three generators with their new defaults reproduces the
  committed data byte for byte.
- Schema: `licenses.txt` added (optional; `licensed_table_name`,
  `license_spdx_id`, `custom_license_url`; primary key `licensed_table_name`).
- Schema: `fare_products.amount` loses its `NON_NEGATIVE` bound, so a negative
  amount no longer draws `number_out_of_range`.
- Schema: `trips.trip_headsign` goes from optional to recommended, so an empty
  headsign now draws `missing_recommended_field` through the typing stage.
- Schema: `transfers.min_transfer_time` goes from optional to conditionally
  required. The loader treats that as inert, as upstream does; the condition
  itself is listed under "Left as work".
- `unused_station`: INFO -> WARNING, in the rule's registration and its notice.
- `non_ascii_or_non_printable_char`: context key `columnName` -> `fieldName`.
- `trip_distance_exceeds_shape_distance` and its `_below_threshold` sibling:
  `csvRowNumber` added after `tripId`. Per `TripAndShapeDistanceValidator.java`
  at `v9.0.0` it is `trip.csvRowNumber()`, the trip's row in `trips.txt`. The
  validator's only other change memoises each shape's farthest point, which does
  not change output.
- Pin constants: the `--tag` defaults in the three generators, the tag assertion
  in `tests/test_manifest.py`, `UPSTREAM_TAG` in `differential.yml`, and the pin
  line in the README.

## Left as work

`tests/test_manifest.py::test_manifest_carries_the_full_upstream_surface` fails
by name on the 19 codes below, which is the intended state of this branch until
each one has a rule module and both fixtures.

New codes, by upstream validator:

- `LicenseValidator` (new): `missing_license_spdx_id_or_custom_license_url`
  (ERROR), `forbidden_license_spdx_id_or_custom_license_url` (ERROR),
  `invalid_license_spdx_id` (ERROR), `deprecated_license_spdx_id` (WARNING),
  `licenses_unknown_table_name` (WARNING). Needs the SPDX list upstream bundles
  in `util/SpdxLicenseList.java`.
- `StopStationDistanceValidator` (new): `stops_too_close`, `stations_too_close`,
  `stop_too_close_to_non_parent_station` (all WARNING, under 2 m).
- `ParentStationDistanceValidator` (new): `child_stop_far_from_parent_station`
  (INFO), `child_stop_too_far_from_parent_station` (WARNING, over 10 km).
- `ParentStationValidator` (modified): `parent_station_missing_timezone` (INFO).
- `PathwayModeFieldsValidator` (new): `irrelevant_max_slope_set_for_pathway_mode`
  (WARNING).
- `DuplicateTripsValidator` (new): `duplicate_trips` (WARNING).
- `TooManyConsecutiveStopTimesWithSameTimeValidator` (new):
  `too_many_consecutive_stop_times_with_same_time` (INFO).
- `TransferWalkingSpeedValidator` (new): `transfer_walking_speed_too_fast` (INFO).
- `TranslationFieldAndReferenceValidator` (modified):
  `translation_unknown_field_name`, `translation_unknown_field_value` (WARNING).
- Engine: `empty_required_file` (ERROR), `invalid_line_ending` (ERROR), both
  constructed by the table loader.

Existing codes whose conditions moved, per the release notes. The Java is not
read yet:

- `missing_required_field`: `TripShapeIdConditionalValidator` (new;
  `trips.shape_id` when continuous pickup or drop-off is set in `routes.txt` or
  `stop_times.txt`), `TransferMinTransferTimeConditionalValidator` (new;
  `min_transfer_time` when `transfer_type` is 2),
  `TransferStopIdsConditionalValidator` (modified; stop ids now also required
  when `transfer_type` is empty).
- `missing_recommended_file`: `MissingShapesFileValidator` (new; absent
  `shapes.txt` on a feed with no demand-responsive service).
- `csv_parsing_failed`: unescaped quotes inside a field (`parsing/CsvFile.java`,
  `parsing/RowParser.java`).

Upstream sources the generator diff does not classify, modified between the
two tags and not yet read. Each is either a refactor or a behaviour change, and
only the Java says which:

- Validators: `FeedServiceWindowValidator`, `MatchingFeedAndAgencyLangValidator`,
  `MissingFeedInfoValidator`, `MissingTripEdgeValidator`,
  `OverlappingPickupDropOffZoneValidator`, `PickupBookingRuleIdValidator`,
  `ShapeIncreasingDistanceValidator`, `ShapeToStopMatchingValidator`,
  `StopTimeArrivalAndDepartureTimeValidator`,
  `StopTimeIncreasingDistanceValidator`, `StopTimeTravelSpeedValidator`,
  `TripHeadsignValidator`, `TripWithShapeDistTraveledButNoShapeDistancesValidator`.
- Notices whose context did not change: `DuplicateKeyNotice`, `EmptyFileNotice`,
  `InvalidLanguageCodeNotice`, `MixedCaseRecommendedFieldNotice`,
  `PointNearOriginNotice`, `PointNearPoleNotice`,
  `StartAndEndRangeEqualNotice`, `StartAndEndRangeOutOfOrderNotice`.
- Report and loading: `NoticeContainer`, `ValidationReport`,
  `JsonReportSummary`, `JsonReportSummaryGenerator`, `HtmlReportGenerator`,
  `reportsummary/model/{FeedMetadata,ReportSummary,TableMetadata}`,
  `GtfsFeedLoader`, `TableLoader`, `CsvFileLoader`, `GeoJsonFileLoader`.
- Utilities: `S2Earth`, `CalendarUtil`, `ServiceIntervalCache`,
  `util/shape/{ShapePoints,Problem}`, `input/CountryCode`.

## Owed

The jar-derived data was not regenerated, because it needs the `v9.0.0` jar:
`notice_descriptions.json` and `notice_schema.json`
(`tools/sync_notice_descriptions.py`, `tools/sync_notice_schema.py`), the
reference data from `tools/sync_reference_data.py`, `jts_messages.json`, and the
HTML golden. Upstream rewrote the doc comments on at least the two
`TripAndShapeDistanceValidator` notices, so the descriptions have moved.

The differential corpus sweep. The baseline was measured against the v8.0.1 jar
and is now stale:

    tools/fetch_real_corpus.py && PYTHON=.venv/bin/python tools/sweep_real_corpus.sh <jar>

Until it runs, the agreement rate in the README describes the old pin.
