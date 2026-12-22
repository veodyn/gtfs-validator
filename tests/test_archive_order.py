from __future__ import annotations

import datetime
import json
import zipfile

import pytest

from gtfs_validator import parallel_load
from gtfs_validator.archiveorder import ArchiveOrderedNotices
from gtfs_validator.cli import main
from gtfs_validator.notices import LoadPlace, LoadStage, Notice, NoticeContainer, Severity
from gtfs_validator.pipeline import run_validation

DATE = datetime.date(2026, 7, 27)
FIELD_CODE = "missing_required_field"
RECOMMENDED_CODE = "missing_recommended_field"
STOPS = "stop_id,stop_name,stop_lat,stop_lon\nS1,One,0.1,0.1\n"
STOP_TIMES = (
    "trip_id,arrival_time,departure_time,stop_id,stop_sequence\n"
    "T1,08:00:00,08:00:00,,1\n"
    ",08:01:00,08:01:00,S1,2\n"
    "T1,08:02:00,08:02:00,,3\n"
)
TRANSFERS = (
    "from_stop_id,to_stop_id,transfer_type,min_transfer_time,from_trip_id,to_trip_id\n"
    ",S1,0,,,\n"
    "S1,S1,2,,,\n"
    "S1,S1,4,,,T1\n"
)
POLYGON_NEAR_ORIGIN = json.dumps(
    {
        "type": "FeatureCollection",
        "features": [
            {
                "type": "Feature",
                "id": "L1",
                "properties": {},
                "geometry": {
                    "type": "Polygon",
                    "coordinates": [[[0, 0], [5, 0], [5, 5], [0, 0]]],
                },
            }
        ],
    }
)


def samples_by_code(tmp_path, files, threads="1"):
    archive_path = tmp_path / "feed.zip"
    with zipfile.ZipFile(archive_path, "w") as archive:
        for filename, text in files.items():
            archive.writestr(filename, text)
    out = tmp_path / f"out{threads}"
    main(["-i", str(archive_path), "-o", str(out), "-d", "2026-07-27", "-t", threads])
    report = json.loads((out / "report.json").read_text())
    return {notice["code"]: notice["sampleNotices"] for notice in report["notices"]}


def places(samples):
    return [(s["filename"], s["csvRowNumber"], s["fieldName"]) for s in samples]


STOP_TIME_ROWS = [
    ("stop_times.txt", 2, "stop_id"),
    ("stop_times.txt", 3, "trip_id"),
    ("stop_times.txt", 4, "stop_id"),
]
TRANSFER_ROWS_THEN_TABLE = [
    ("transfers.txt", 3, "min_transfer_time"),
    ("transfers.txt", 2, "from_stop_id"),
]


@pytest.mark.parametrize(
    ("archive", "expected"),
    [
        (("stop_times.txt", "transfers.txt"), STOP_TIME_ROWS + TRANSFER_ROWS_THEN_TABLE),
        (("transfers.txt", "stop_times.txt"), TRANSFER_ROWS_THEN_TABLE + STOP_TIME_ROWS),
    ],
)
def test_required_fields_follow_the_archive_then_the_row_then_the_table_end(
    tmp_path, archive, expected
):
    texts = {"stop_times.txt": STOP_TIMES, "transfers.txt": TRANSFERS}
    files = {name: texts[name] for name in archive} | {"stops.txt": STOPS}
    assert places(samples_by_code(tmp_path, files)[FIELD_CODE]) == expected


def test_a_multi_file_source_reports_after_every_table(tmp_path):
    files = {
        "transfers.txt": TRANSFERS,
        "stops.txt": STOPS,
        "stop_times.txt": STOP_TIMES.replace("\n,08:01:00", "\nT1,08:01:00"),
    }
    assert places(samples_by_code(tmp_path, files)[FIELD_CODE])[-1] == (
        "transfers.txt",
        4,
        "from_trip_id",
    )


def test_recommended_fields_follow_the_archive(tmp_path):
    files = {
        "pathways.txt": "pathway_id,from_stop_id,to_stop_id,pathway_mode,is_bidirectional\n"
        "P1,S1,S1,1,1\n",
        "feed_info.txt": "feed_publisher_name,feed_publisher_url,feed_lang\nP,http://a.com,en\n",
        "agency.txt": "agency_name,agency_url,agency_timezone\nA,http://a.com,America/New_York\n",
        "fare_media.txt": "fare_media_id,fare_media_name,fare_media_type\nM1,,2\n",
    }
    reported = [s["filename"] for s in samples_by_code(tmp_path, files)[RECOMMENDED_CODE]]
    assert list(dict.fromkeys(reported)) == list(files)


@pytest.mark.parametrize(
    "archive",
    [
        ("shapes.txt", "locations.geojson", "stops.txt"),
        ("locations.geojson", "stops.txt", "shapes.txt"),
        ("stops.txt", "shapes.txt", "locations.geojson"),
    ],
)
def test_points_near_the_origin_follow_the_archive(tmp_path, archive):
    texts = {
        "stops.txt": STOPS,
        "shapes.txt": "shape_id,shape_pt_lat,shape_pt_lon,shape_pt_sequence\nH1,0.2,0.2,1\n",
        "locations.geojson": POLYGON_NEAR_ORIGIN,
    }
    samples = samples_by_code(tmp_path, {name: texts[name] for name in archive})
    reported = [s["filename"] for s in samples["point_near_origin"]]
    assert tuple(dict.fromkeys(reported)) == archive


def test_duplicate_keys_follow_the_archive(tmp_path):
    files = {
        "stops.txt": STOPS + "S1,Again,40,40\n",
        "agency.txt": "agency_id,agency_name,agency_url,agency_timezone\n"
        "A,A,http://a.com,America/New_York\n"
        "A,B,http://a.com,America/New_York\n",
    }
    samples = samples_by_code(tmp_path, files)["duplicate_key"]
    assert [s["filename"] for s in samples] == ["stops.txt", "agency.txt"]


def test_a_later_table_cannot_crowd_out_an_earlier_one_above_the_cap(tmp_path):
    media = "".join(f"M{k},,2\n" for k in range(2_500))
    pathways = "".join(f"P{k},S1,S1,1,1\n" for k in range(10))
    files = {
        "pathways.txt": "pathway_id,from_stop_id,to_stop_id,pathway_mode,is_bidirectional\n"
        + pathways,
        "fare_media.txt": f"fare_media_id,fare_media_name,fare_media_type\n{media}",
    }
    samples = samples_by_code(tmp_path, files)[RECOMMENDED_CODE]
    assert [s["filename"] for s in samples] == ["pathways.txt"] * 10 + ["fare_media.txt"] * 990


@pytest.mark.parametrize("split_bytes", [1, parallel_load._SPLIT_BYTES])
def test_the_order_is_the_same_across_thread_counts(tmp_path, monkeypatch, split_bytes):
    monkeypatch.setattr(parallel_load, "_SPLIT_BYTES", split_bytes)
    files = {"transfers.txt": TRANSFERS, "stop_times.txt": STOP_TIMES, "stops.txt": STOPS}
    assert samples_by_code(tmp_path, files, "3") == samples_by_code(tmp_path, files, "1")


@pytest.mark.parametrize("threads", [1, 3])
def test_capping_while_running_keeps_what_capping_the_whole_sequence_keeps(
    tmp_path, monkeypatch, threads
):
    monkeypatch.setattr(parallel_load, "_SPLIT_BYTES", 1)
    archive_path = tmp_path / "feed.zip"
    with zipfile.ZipFile(archive_path, "w") as archive:
        archive.writestr("transfers.txt", TRANSFERS)
        archive.writestr("stops.txt", STOPS * 3)
        archive.writestr("stop_times.txt", STOP_TIMES)
    whole = NoticeContainer()
    run_validation(archive_path, whole, NoticeContainer(), validation_date=DATE)
    capped = NoticeContainer(max_total=14, max_per_type=2)
    run_validation(archive_path, capped, NoticeContainer(), validation_date=DATE, threads=threads)
    expected = NoticeContainer(max_total=14, max_per_type=2)
    expected.merge(whole)
    assert len(whole.in_order()) > len(expected.in_order())
    assert capped.in_order() == expected.in_order()


def notice(code, row=None, place=None):
    context = {} if row is None else {"csvRowNumber": row}
    return Notice(code, Severity.ERROR, context, place)


def container_of(*notices):
    container = NoticeContainer()
    container.add_all(notices)
    return container


def released(ordered, destination):
    ordered.release()
    return [(n.code, n.context.get("csvRowNumber")) for n in destination.in_order()]


def test_every_stage_of_one_table_takes_its_place():
    destination = NoticeContainer()
    ordered = ArchiveOrderedNotices(destination, ["a.txt"])
    ordered.add(notice("across_tables"))
    ordered.merge(container_of(notice("table_end", 2, LoadPlace("a.txt", LoadStage.TABLE))))
    ordered.add(notice("duplicate_key", None, LoadPlace("a.txt", LoadStage.INDEX)))
    ordered.merge_at(
        LoadPlace("a.txt", LoadStage.PARSE),
        container_of(
            notice("unknown_column"),
            notice("invalid_url", 2),
            notice("mixed_case_recommended_field", 2),
            notice("invalid_url", 5),
            notice("csv_parsing_failed"),
            notice("invalid_line_ending"),
        ),
    )
    ordered.merge_at(
        LoadPlace("a.txt", LoadStage.ENTITY),
        container_of(notice("row_rule", 2), notice("row_rule", 4)),
    )
    assert released(ordered, destination) == [
        ("unknown_column", None),
        ("mixed_case_recommended_field", 2),
        ("row_rule", 2),
        ("invalid_url", 2),
        ("row_rule", 4),
        ("invalid_url", 5),
        ("csv_parsing_failed", None),
        ("duplicate_key", None),
        ("table_end", 2),
        ("invalid_line_ending", None),
        ("across_tables", None),
    ]


def test_the_total_cap_is_spent_in_released_order():
    destination = NoticeContainer(max_total=3)
    ordered = ArchiveOrderedNotices(destination, ["a.txt", "b.txt"])
    for filename in ("b.txt", "a.txt"):
        ordered.merge_at(
            LoadPlace(filename, LoadStage.PARSE),
            container_of(*(notice(filename, row) for row in (2, 3, 4))),
        )
    assert released(ordered, destination) == [
        ("a.txt", 2),
        ("a.txt", 3),
        ("a.txt", 4),
        ("b.txt", 2),
    ]
    assert destination.count_for("b.txt2") == 3
    assert destination.error_count() == 6


def test_a_container_caps_each_load_place_of_a_code_separately():
    container = NoticeContainer(max_per_type=2)
    first, second = (LoadPlace(name, LoadStage.ENTITY) for name in ("a.txt", "b.txt"))
    container.add_all(notice("c", row, first) for row in range(5))
    container.add_all(notice("c", row, second) for row in range(5))
    assert [n.place for n in container.in_order()] == [first, first, second, second]
    assert container.count_for("c2") == 10
