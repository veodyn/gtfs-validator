from __future__ import annotations

import gc
import json
import zipfile
from datetime import date

from gtfs_validator.cli import main
from gtfs_validator.summary import RUN_DEPENDENT, FeedFacts, RunConfig, build_summary, normalise
from gtfs_validator.summary.performance import PerformanceTracker
from test_summary_features import CLEAN_FEED

UPSTREAM_PHASES = ["input", "loadTables", "multiFileValidators", "feedMetadata"]
UPSTREAM_KEY_ORDER = [
    "phaseWallTimeSeconds",
    "cpuTimeSeconds",
    "processCpuTimeSeconds",
    "gcCount",
    "gcTimeSeconds",
]

CONFIG = RunConfig(
    validator_version="0",
    validated_at="2026-06-01T00:00:00Z",
    gtfs_input="file:///feed.zip",
    threads=1,
    output_directory="out",
    system_errors_report_name="system_errors.json",
    validation_report_name="report.json",
    html_report_name="report.html",
    country_code="ZZ",
    date_for_validation=date(2026, 6, 1),
)
FACTS = FeedFacts(feed_info={}, feed_info_display={}, agencies=[], files=[], counts={})


def _run_cli(tmp_path, threads: int = 1) -> dict:
    feed = tmp_path / "feed.zip"
    with zipfile.ZipFile(feed, "w") as archive:
        for name, text in CLEAN_FEED.items():
            archive.writestr(name, text)
    out = tmp_path / f"out{threads}"
    main(["-i", str(feed), "-o", str(out), "-d", "2026-06-01", "-t", str(threads)])
    return json.loads((out / "report.json").read_bytes())["summary"]


def test_the_metrics_sit_between_the_memory_records_and_the_counts(tmp_path):
    keys = list(_run_cli(tmp_path))
    assert keys.index("performanceMetrics") == keys.index("memoryUsageRecords") + 1
    assert keys.index("counts") == keys.index("performanceMetrics") + 1


def test_the_metrics_carry_upstreams_phases_and_key_order(tmp_path):
    metrics = _run_cli(tmp_path)["performanceMetrics"]
    assert list(metrics) == UPSTREAM_KEY_ORDER
    assert list(metrics["phaseWallTimeSeconds"]) == UPSTREAM_PHASES


def test_worker_processes_count_towards_the_process_cpu_time(tmp_path):
    metrics = _run_cli(tmp_path, threads=2)["performanceMetrics"]
    assert metrics["processCpuTimeSeconds"] >= metrics["cpuTimeSeconds"]


def test_a_feed_that_never_opened_has_no_metrics():
    summary = build_summary(CONFIG, None, None, performance={"gcCount": 0})
    assert "performanceMetrics" not in summary


def test_the_metrics_are_run_dependent_and_normalised_away():
    summary = build_summary(CONFIG, FACTS, 1.0, performance={"gcCount": 0})
    assert "performanceMetrics" in RUN_DEPENDENT
    assert "performanceMetrics" not in normalise({"summary": summary})["summary"]


def test_stopping_the_tracker_unhooks_its_collector_callback():
    tracker = PerformanceTracker.begin()
    tracker.input_ready()
    gc.collect()
    metrics = tracker.stop()
    assert tracker.on_collection not in gc.callbacks
    assert metrics["gcCount"] >= 1
    assert metrics["gcTimeSeconds"] >= 0.0


def test_a_validation_given_no_tracker_leaves_no_collector_callback(tmp_path):
    from pathlib import Path

    from gtfs_validator.notices import NoticeContainer
    from gtfs_validator.pipeline import run_validation

    feed = tmp_path / "feed.zip"
    with zipfile.ZipFile(feed, "w") as archive:
        for name, text in CLEAN_FEED.items():
            archive.writestr(name, text)
    before = list(gc.callbacks)
    run_validation(Path(feed), NoticeContainer(), NoticeContainer())
    assert gc.callbacks == before


def test_a_tracker_stopped_before_its_input_was_ready_still_unhooks():
    tracker = PerformanceTracker.begin()
    tracker.stop()
    assert tracker.on_collection not in gc.callbacks
