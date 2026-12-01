# gtfs-validator (Python)

[![ci](https://github.com/veodyn/gtfs-validator/actions/workflows/ci.yml/badge.svg)](https://github.com/veodyn/gtfs-validator/actions/workflows/ci.yml)
[![differential](https://github.com/veodyn/gtfs-validator/actions/workflows/differential.yml/badge.svg)](https://github.com/veodyn/gtfs-validator/actions/workflows/differential.yml)
[![pypi](https://img.shields.io/pypi/v/gtfs-validator)](https://pypi.org/project/gtfs-validator/)
[![python](https://img.shields.io/pypi/pyversions/gtfs-validator)](https://pypi.org/project/gtfs-validator/)

A drop-in replacement for the canonical GTFS validator, written in pure Python.
It needs no JVM and has no runtime dependencies.

This project shares a name with the software it reimplements. Below, "upstream"
always means [MobilityData's Java gtfs-validator][upstream], which this is an
independent reimplementation of and is not affiliated with.

```bash
pip install gtfs-validator
gtfs-validator -i feed.zip -o out/
```

You get the same three files the Java validator writes, with the same contents:
`report.json`, `system_errors.json` and `report.html`.

## Why this exists

Upstream is Java. You can run it as a jar, [as a Docker container][upstream-docker],
or behind [the API container][upstream-api] and call it over HTTP. All three mean
a JVM somewhere in your stack: a base image to maintain, a service to keep up, or
a subprocess and a file handoff.

This is the same rule set, reimplemented, for the case where you would rather
have none of that: `pip install`, then import it or call it, in the runner you
already have. It only validates. For working with the feed data itself,
[`gtfs-kit`][gtfs-kit] is good and does not overlap.

## How close is it?

Close enough that swapping the binary is meant to be the entire change. That
claim is tested rather than asserted: both reports run against the pinned jar on
the same feeds, and any difference fails the build. That is the `differential`
badge above. It runs weekly and on any change to `src/` or `tools/`, so unlike the
`ci` one it is not a statement about the newest commit.

| | |
|---|---|
| Notice codes | 173 of upstream's 176. The other three are deprecated classes upstream never constructs. |
| `report.json` | Identical, including the `summary` block and the order of keys inside it. |
| `report.html` | Byte-identical. |
| CLI flags | All 17, `--help` included, plus `--fail-on-error`, which upstream has no equivalent for. |
| Exit codes | Identical, including the surprising ones. |

Three fields differ on purpose. `summary.validatorVersion` reports this project's
own version rather than `9.0.0`, because the field names the validator that ran
and an archived report should say which of the two produced it. And
`summary.memoryUsageRecords` and `summary.performanceMetrics` carry Python
measurements under Java's field names, because the JVM heap and thread concepts
they are named for have no CPython equivalent. The full list is below.

### Exit codes are worth reading twice

They are upstream's, and they are not what most people guess:

| Situation | Exit |
|---|---|
| Feed is fine | 0 |
| Feed carries ERROR notices | 0 |
| Archive opened, then a table failed to parse | 0, with the failure in `system_errors.json` |
| Archive could not be opened at all | 255 |
| Archive opened, but a file in it could not be (an unsupported compression method, an encrypted entry) | 255, and no reports are written at all |
| Bad combination of flags, or an `--http_header` with no name | 1 |

A feed full of errors exits 0 because the report is the output, and a nonzero
status means the tool itself failed. If you want the other behaviour, pass
`--fail-on-error`. It is off by default so that swapping the binary cannot
silently change what your pipeline does.

## Deliberate differences

Everything here was measured against the pinned jar and kept on purpose. Anything
*not* on this list is a bug worth reporting.

**Floating point, in the trailing digits.** Distances and coordinates that pass
through S2 geometry can differ in their trailing digits, because one ulp of `sin`
inside S2's `toPoint` gets amplified by cancellation. Notice codes and counts are
identical; only context values move. On probe feeds the worst case measured for a
latitude is 2.8e-14 degrees, and it affects 52.9% of transfer-sized pairs for the
`S2Point` overload. On the 60 real feeds in `tools/real_corpus.json` the largest
differences were 1.8e-9 m in a stop-to-shape distance and 3e-13 degrees in a
matched location. This is the one difference you are likely to see on a real
feed.

**Number formatting, on a handful of values.** JDK 17 predates the shortest-repr
algorithm, so it sometimes prints more digits than the shortest decimal that
round-trips, where Python prints the shortest. Upstream is not wrong here, it is
old, and this shrinks to nothing when the pin moves past JDK 19.

**Two message strings.** `malformed_json` carries Java exception text on
upstream's side that a Python implementation cannot reproduce verbatim.
`csv_parsing_failed` reproduces univocity's message, settings dump included, except
when the parser's reused field buffer holds a line break, left there by the failing
field or by any earlier one: the jar then appends that buffer's stale contents,
which this project does not reproduce. The
codes, counts and every other context field match.

**`invalid_line_ending` on a deflated table whose parse stopped early.** The jar
reports only what its reader had pulled through, which for a deflated entry is a
1,048,576-character buffer plus however far the last inflater read overshot. The
overshoot depends on the compressed data; it measured between 7,926 and 8,124 bytes,
and this project assumes 8,192. A first bad line ending inside that window, on a
table that also failed to parse, is reported here and not by the jar.

**Five things in the report and CLI.** `summary.validatorVersion` names this
project rather than `9.0.0`. `summary.memoryUsageRecords` and
`summary.performanceMetrics` carry Python measurements under Java's field names,
since the JVM heap concepts they are named for have no CPython equivalent;
`performanceMetrics` leaves out `allocatedBytes`, `peakHeapAfterGcBytes` and
`liveHeapAfterPhaseBytes`, which have nothing to measure here.
`feedInfo["Feed Language"]` is always English, where upstream's answer depends on
the host JVM's locale, because a report should not change with the machine that
produced it. `--url` without `--storage_directory` streams the download to a
temporary file rather than into memory, which keeps a several-hundred-megabyte
feed off the heap. And this project never asks gtfs-validator.mobilitydata.org
for the latest release, so report.html never carries the jar's "A new version
is available" banner, which the jar prints whenever that endpoint names a
version other than its own.

**A lone surrogate in `locations.geojson`.** A `\ud800` escape in a feature id
reaches the report as a valid Java string, but the v9.0.0 jar's `BufferedWriter`
refuses to encode an unmappable lone surrogate, so its `report.json` and
`system_errors.json` end at that character, with part of the last 8192-character
buffer written again, and it exits 0. This project writes the whole report with the
surrogate escaped as Gson would (`\ud800`), so the file stays valid JSON.
`report.html` matches the jar: the surrogate is the decimal reference `&#55296;`.

**One known defect, not a difference.** A `shape_dist_traveled` of `NaN` draws
`number_out_of_range` here and nothing from upstream, because Java's
`Double.compareTo` orders NaN above positive infinity so neither bound can fire.
That one is ours to fix.

## Working on it

```bash
python -m pip install -e ".[dev]"
python -m pytest
```

Six checks cover different ground, and each has caught defects the others could
not. The first two run in CI on every push; the four that need a JDK and the
pinned jar run on their own schedule and on any pull request touching `src/` or
`tools/`, in `.github/workflows/differential.yml`:

```bash
python -m pytest                                    # behaviour, per unit
ruff check src/ tests/ tools/                       # style and the lint rules
DATE=2026-06-01 PYTHON=.venv/bin/python \
  tools/diff_against_upstream.sh feed.zip jar.jar   # notices, per feed
DATE=2026-06-01 PYTHON=.venv/bin/python \
  tools/diff_full_output_against_upstream.sh feed.zip jar.jar   # summary + HTML
PYTHONPATH=src python tools/measure_scale.py        # time and memory, one big feed
python tools/diff_hashmap_against_jdk.py            # HashMap order, 320 orders
python tools/diff_farmhash_against_guava.py         # Guava's fingerprint, 238 cases
```

The differential compares codes, counts and every sample's context. What it
cannot see is cost. Probe feeds are a handful of rows, so a rule that is
quadratic in calendar length emits identical notices and a green diff.
`measure_scale.py` exists for that.

The last two compare a ported Java semantic against the JDK and against Guava,
rather than comparing validators. That sounds excessive until you learn that
`HashMap` iteration order decides which 1,000 notices a report keeps, and that
the harness found a `farmHashFingerprint64` transcribed with one of its loads
eight bytes late, wrong only for inputs between 33 and 64 bytes.

What none of them covers is input nobody thought to build. Every parity defect
found late was on a feed shape no probe carried, so a green run means "matches on
the feeds we have".

Coverage is 94% with branch coverage on, and CI fails under 93. `report.html` is
additionally pinned byte for byte by `tests/golden/report.html`, so a refactor
that reflows the page fails in the suite rather than waiting for a differential
run. Regenerate that file with `python tools/regenerate_html_golden.py`, and read
the diff: a changed golden is a changed report.

## Relationship to upstream

An independent reimplementation, not an official port, not affiliated with
MobilityData and not endorsed by them. Notice codes, severities and context field
names come from their Apache-2.0 project. The shared name describes what the
software does; it is not a claim of origin.

The pin is v9.0.0. `tools/check_upstream.py` reports when the validator or the
GTFS spec moves past it, and those are two different signals. Parity is with the
jar, so a spec change MobilityData have merged but not shipped is recorded in
`upstream/pending-spec-changes.md` and changes nothing here until a release
implements it.

## License

MIT; see [`LICENSE`](LICENSE).

A few files are copied from upstream rather than derived from it, and stay under
its Apache-2.0 licence: the HTML report template, and two data files generated by
running the jar. [`NOTICE`](NOTICE) names each one and explains the shared name.

[upstream]: https://github.com/MobilityData/gtfs-validator
[upstream-docker]: https://github.com/MobilityData/gtfs-validator#using-docker
[upstream-api]: https://github.com/MobilityData/gtfs-validator-api
[gtfs-kit]: https://pypi.org/project/gtfs-kit/
