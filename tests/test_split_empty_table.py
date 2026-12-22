import json
import zipfile

import pytest

from gtfs_validator import parallel_load
from gtfs_validator.cli import main
from gtfs_validator.container import open_feed
from gtfs_validator.error_ids import carry
from gtfs_validator.loading import _load_table
from gtfs_validator.loadops import _replay
from gtfs_validator.notices import NoticeContainer
from gtfs_validator.schema import Presence, load_schemas
from gtfs_validator.split_load import split_worker
from gtfs_validator.store import FeedStore

WORKERS = 3
REQUIRED_TABLE = "stop_times.txt"
OPTIONAL_TABLE = "shapes.txt"
STOP_TIMES_HEADER = "trip_id,arrival_time,departure_time,stop_id,stop_sequence,unknown_col\n"
SHAPES_HEADER = "shape_id,shape_pt_lat,shape_pt_lon,shape_pt_sequence,unknown_col\n"
GOOD_ROW = "T1,08:00:00,08:00:00,S1,1,x\n"
BAD_ROW = "T1,bad-time,08:00:00,S1,1,x\n"


def _write_feed(path, table, content):
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr(table, content)


def _outcome(load, notices):
    return (
        load.status,
        [(n.code, n.context) for n in notices.in_order()],
        notices._counts,
        notices.error_count(),
    )


def _sequential(tmp_path, feed_path, table):
    notices = NoticeContainer()
    feed = open_feed(feed_path)
    with FeedStore.open(tmp_path / "seq.db") as store:
        load = _load_table(feed, load_schemas()[table], store, notices, "")
    feed.close()
    return _outcome(load, notices)


def _worker_shares(tmp_path, feed_path, table):
    caps = (NoticeContainer().max_total, NoticeContainer().max_per_type)
    return [
        split_worker(
            str(feed_path), table, WORKERS, index, str(tmp_path / f"w{index}.db"), "", caps
        )
        for index in range(WORKERS)
    ]


def _absorbed(tmp_path, feed_path, table, shares):
    notices = NoticeContainer()
    caps = (notices.max_total, notices.max_per_type)
    feed = open_feed(feed_path)
    with FeedStore.open(tmp_path / "main.db") as store:
        load, ops, failure = parallel_load._absorb_shares(
            table, shares, feed, load_schemas(), store, caps, ""
        )
    feed.close()
    assert failure is None
    _replay(notices, ops)
    return _outcome(load, notices)


@pytest.mark.parametrize(
    ("table", "content", "expected_empty_notices"),
    [
        pytest.param(REQUIRED_TABLE, STOP_TIMES_HEADER, 1, id="required-header-only"),
        pytest.param(REQUIRED_TABLE, STOP_TIMES_HEADER + "\n\n\n\n", 1, id="required-blank-lines"),
        pytest.param(REQUIRED_TABLE, STOP_TIMES_HEADER + BAD_ROW * 4, 0, id="all-rows-fail-typing"),
        pytest.param(
            REQUIRED_TABLE, STOP_TIMES_HEADER + BAD_ROW, 0, id="only-one-share-fails-typing"
        ),
        pytest.param(OPTIONAL_TABLE, SHAPES_HEADER, 0, id="optional-header-only"),
        pytest.param(REQUIRED_TABLE, STOP_TIMES_HEADER + GOOD_ROW, 0, id="one-share-has-the-row"),
    ],
)
def test_split_load_reports_empty_tables_as_the_sequential_load_does(
    tmp_path, table, content, expected_empty_notices
):
    feed_path = tmp_path / "feed.zip"
    _write_feed(feed_path, table, content)
    sequential = _sequential(tmp_path, feed_path, table)
    shares = _worker_shares(tmp_path, feed_path, table)
    split = _absorbed(tmp_path, feed_path, table, shares)
    assert split == sequential
    assert [code for code, _ in split[1]].count("empty_required_file") == expected_empty_notices


def test_the_sequential_reload_of_a_failed_share_reports_the_empty_table_once(tmp_path):
    feed_path = tmp_path / "feed.zip"
    _write_feed(feed_path, REQUIRED_TABLE, STOP_TIMES_HEADER)
    failed_share = (None, [], carry(RuntimeError("worker died")), 0)
    reloaded = _absorbed(tmp_path, feed_path, REQUIRED_TABLE, [failed_share])
    assert reloaded == _sequential(tmp_path, feed_path, REQUIRED_TABLE)
    assert [code for code, _ in reloaded[1]].count("empty_required_file") == 1


def test_the_chosen_tables_have_the_presence_the_cases_assume():
    schemas = load_schemas()
    assert schemas[REQUIRED_TABLE].presence is Presence.REQUIRED
    assert schemas[OPTIONAL_TABLE].presence is not Presence.REQUIRED


def test_a_split_header_only_required_table_reports_identically_through_the_cli(
    tmp_path, monkeypatch
):
    monkeypatch.setattr(parallel_load, "_SPLIT_BYTES", 1)
    feed_path = tmp_path / "feed.zip"
    _write_feed(feed_path, REQUIRED_TABLE, STOP_TIMES_HEADER)

    def notices(threads):
        out = tmp_path / f"t{threads}"
        args = ["-i", str(feed_path), "-o", str(out), "-d", "2026-07-27", "-t", str(threads)]
        assert main(args) == 0
        return json.loads((out / "report.json").read_text())["notices"]

    one = notices(1)
    assert notices(WORKERS) == one
    assert "empty_required_file" in [notice["code"] for notice in one]
