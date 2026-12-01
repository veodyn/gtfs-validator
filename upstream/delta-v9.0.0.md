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

## Ported after the bump

Every v9.0.0 notice code is implemented, and `test_manifest` passes. The work is
listed by surface:

- licenses.txt: the five `LicenseValidator` codes, plus its `duplicate_key`
  notices for normalised table names. The SPDX list is generated from the jar's
  bundled `spdx/licenses.json` (3.29.0) by `tools/sync_spdx_licenses.py`.
- Stops and stations: `stops_too_close`, `stations_too_close`,
  `stop_too_close_to_non_parent_station`, both parent-distance codes,
  `parent_station_missing_timezone`, and `irrelevant_max_slope_set_for_pathway_mode`
  with the `missing_recommended_field` notices `PathwayModeFieldsValidator` also
  emits.
- Trips: `duplicate_trips`, `too_many_consecutive_stop_times_with_same_time`, the
  `trips.shape_id` condition on `missing_required_field`, `MissingShapesFileValidator`
  on `missing_recommended_file`, and `TripHeadsignValidator` skipping only the
  circular trip.
- Transfers and translations: `transfer_walking_speed_too_fast`, the
  `min_transfer_time` and blank-`transfer_type` conditions, and both
  `translation_unknown_field_*` codes with the validator's new early exit.
- Engine: `empty_required_file`, `invalid_line_ending`, univocity's strict
  unescaped-quote handling (with the read-ahead row loss), and bare CR read as
  data. `open_raw_view` keeps the lenient pre-v9 quote handling, because it
  exists to reproduce a lenient reader.
- Changed behaviour with no code change: a reversed calendar row is skipped,
  `feed_info.txt` with no rows counts as missing, and Guava 33 pre-sizes
  multimaps at 16 buckets instead of 32, which reorders samples on small feeds
  (`javahash.py`).
- Report and CLI: notice retention limits (2,000 per code, 200,000 in total),
  the v9 HTML template and its 50-row tables, `summary.performanceMetrics`,
  repeatable `--http_header`, `-q`, and exit 255 for a zip entry the jar cannot
  open.
- Jar-derived data regenerated at v9.0.0: notice schema and descriptions,
  `phone_lengths.json` (libphonenumber 9.0.44), `tlds.json` (commons-validator
  1.11.0). URL, email and phone checks ported to the new library versions.
- Bugs that were already there before v9 and surfaced while porting, now fixed:
  Gson's number and string escaping in report.json, empty service-window bounds,
  and `missing_required_field` sources no longer lost when one source table
  fails.
- A lone surrogate escape (`\ud800`) in `locations.geojson` is a valid Java
  String, so the jar loads the file. What it writes differs by file, measured on
  the v9.0.0 jar:
  - `report.json` and `system_errors.json` go through
    `Files.newBufferedWriter`, whose UTF-8 encoder reports an unmappable
    character. Gson stops mid-document, the exception is logged, and the file is
    cut at the first lone surrogate with exit 0, with part of the last 8192-char
    buffer written again. This is a deliberate difference (README): we write the
    whole report with the surrogate escaped as `\ud800`.
  - `report.html` goes through `FileWriter`, whose encoder replaces, but
    Thymeleaf has already escaped the surrogate to `&#55296;` (decimal
    code point), so the page is complete.
  - A feature `id` or geometry `type` carrying one loads, is compared in memory,
    and never matches a CSV id, since CSV decoding cannot yield a lone
    surrogate. Ours stores it with each lone surrogate spelled as U+FFFE and four
    hex digits. `surrogatepass` bytes bind as a BLOB and read back as `bytes`,
    which `duplicate_geography_id` hashes and prints as `str`, so the in-band
    spelling stays.
  - A surrogate in a `properties` key or value is never read and changes nothing.

Upstream files that only refactored, with no output change, were read and
cleared one by one.

## Verified

- Full suite green. `tools/measure_scale.py`: 27.8 s, 117 MB peak.
- 385 probe feeds against the v9.0.0 jar with `DATE=2026-06-01`. Of these:
  - 354 match.
  - 8 differ only in the last floating-point digit. The v8.0.1 jar printed the
    same digits, and the README already lists this.
  - 11 abort with exit 255 and no report on both sides.
  - 6 are other differences listed in the README: the univocity stale-buffer
    message, the deflated line-ending window, and the `malformed_json` wording.
  - 6 were open: the two corrupt-deflate probes, `method12`, and the unshrink,
    implode and deflate64 probes. All six match since zip entries are read the
    way Commons Compress reads them (`zipentry.py`, `javareader.py`), with the
    three legacy decoders ported. The same change brought the three
    deflated line-ending window probes into agreement, so 362 of the 385 match.
- All 60 real feeds in `tools/real_corpus.json` (583 MB) against the v9.0.0 jar
  on 2026-12-01, swept from `18dabd2` with `DATE=2026-06-01 THREADS=4` and
  triaged with `tools/classify_sweep_diffs.py`:
  - 39 match.
  - 21 differ only in floating-point digits of S2-derived values, the README's
    first deliberate difference. Notice codes and counts agree on all of them.
    The largest differences were 1.8e-9 m in `geoDistanceToShape` and 3e-13
    degrees in a stop-to-shape `match` location, above the 2.8e-14 degrees the
    probes had measured, so the README now quotes both.
  - No other divergence, and no `system_errors.json` difference on any feed.
  - `1161-GR`, which diverged on v8.0.1 because its legacy translations header
    gated `MissingFeedInfoValidator`, now matches. Its translations header is
    still the legacy one.

## Still open

- `missing_recommended_field` samples drawn from more than one file come out
  in a different order from the jar, in report.html and report.json. Seen on
  probes by two of the porting workers, the same on `18dabd2`; not yet
  reduced to a committed probe.
