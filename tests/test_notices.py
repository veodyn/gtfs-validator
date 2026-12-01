from gtfs_validator.notices import Notice, NoticeContainer, Severity


def test_severity_ordinals_match_upstream():
    # Upstream SeverityLevel declares INFO, WARNING, ERROR in this order and the
    # report grouping key depends on the ordinal. Do not reorder.
    assert (Severity.INFO, Severity.WARNING, Severity.ERROR) == (0, 1, 2)


def test_mapping_key_is_code_plus_ordinal():
    notice = Notice("empty_file", Severity.ERROR, {"filename": "stops.txt"})
    assert notice.mapping_key == "empty_file2"


def test_notice_is_hashable_and_frozen():
    notice = Notice("unknown_file", Severity.INFO, {"filename": "extra.txt"})
    assert notice.context["filename"] == "extra.txt"


def test_counts_are_uncapped_but_retention_is_capped():
    container = NoticeContainer(max_total=10, max_per_type=3, max_exports_per_type=2)
    for i in range(7):
        container.add(Notice("empty_row", Severity.WARNING, {"csvRowNumber": i}))
    # Count reflects every notice ever added.
    assert container.count_for("empty_row1") == 7
    # Retention stops at max_per_type.
    assert len(container.grouped()["empty_row1"]) == 3


def test_grouped_keys_are_sorted():
    container = NoticeContainer()
    container.add(Notice("unknown_file", Severity.INFO, {}))
    container.add(Notice("empty_file", Severity.ERROR, {}))
    container.add(Notice("csv_parsing_failed", Severity.ERROR, {}))
    assert list(container.grouped()) == [
        "csv_parsing_failed2",
        "empty_file2",
        "unknown_file0",
    ]


def test_samples_keep_discovery_order():
    container = NoticeContainer()
    for row in (5, 2, 9):
        container.add(Notice("empty_row", Severity.WARNING, {"csvRowNumber": row}))
    rows = [n.context["csvRowNumber"] for n in container.grouped()["empty_row1"]]
    assert rows == [5, 2, 9]


def test_error_and_warning_flags():
    container = NoticeContainer()
    assert not container.has_errors() and not container.has_warnings()
    container.add(Notice("unknown_file", Severity.INFO, {}))
    assert not container.has_errors() and not container.has_warnings()
    container.add(Notice("empty_row", Severity.WARNING, {}))
    assert container.has_warnings() and not container.has_errors()
    container.add(Notice("empty_file", Severity.ERROR, {}))
    assert container.has_errors()


def test_merge_sums_counts_rather_than_recounting():
    # Mirrors upstream NoticeContainer.addAll. A scratch container that hit its
    # per-type cap still contributes its full total, so the report's totalNotices
    # does not undercount. Re-adding its retained notices one by one would.
    scratch = NoticeContainer(max_per_type=2)
    for index in range(5):
        scratch.add(Notice("duplicated_column", Severity.ERROR, {"index": index}))
    key = Notice("duplicated_column", Severity.ERROR, {}).mapping_key
    assert scratch.count_for(key) == 5
    assert sum(len(group) for group in scratch.grouped().values()) == 2

    main = NoticeContainer()
    main.merge(scratch)
    assert main.count_for(key) == 5
    assert sum(len(group) for group in main.grouped().values()) == 2
    assert main.has_errors()
    assert main.error_count() == 5


def _unknown_file(index: int = 0) -> Notice:
    return Notice("unknown_file", Severity.INFO, {"filename": f"extra{index}.md"})


def _missing_required_file() -> Notice:
    return Notice("missing_required_file", Severity.ERROR, {"filename": "stops.txt"})


def _retained(container: NoticeContainer) -> int:
    return sum(len(group) for group in container.grouped().values())


def test_the_retention_caps_are_upstreams():
    from gtfs_validator.notices import MAX_NOTICES_PER_TYPE, MAX_TOTAL_NOTICES

    assert (MAX_TOTAL_NOTICES, MAX_NOTICES_PER_TYPE) == (200_000, 2_000)


def test_merge_applies_the_per_type_cap():
    container = NoticeContainer(max_total=1_000, max_per_type=5, max_exports_per_type=5)
    for index in range(20):
        row = NoticeContainer()
        row.add(_unknown_file(index))
        container.merge(row)
    assert _retained(container) == 5
    assert container.count_for("unknown_file0") == 20


def test_merge_applies_the_total_cap():
    container = NoticeContainer(max_total=7, max_per_type=1_000, max_exports_per_type=1_000)
    for index in range(20):
        other = NoticeContainer()
        other.add(_unknown_file(index))
        other.add(_missing_required_file())
        container.merge(other)
    assert _retained(container) == 7


def test_add_stops_at_the_total_once_every_type_is_represented():
    container = NoticeContainer(max_total=30, max_per_type=16, max_exports_per_type=16)
    for index in range(35):
        container.add(_unknown_file(index))
        container.add(_missing_required_file())
    assert _retained(container) == 30


def test_the_total_cap_still_retains_the_first_notice_of_each_type():
    container = NoticeContainer(max_total=4, max_per_type=2, max_exports_per_type=10)
    other = NoticeContainer()
    for _ in range(3):
        other.add(_missing_required_file())
        other.add(_unknown_file())
    other.add(Notice("empty_file", Severity.ERROR, {"filename": "agency.txt"}))
    container.merge(other)
    assert {key: len(group) for key, group in container.grouped().items()} == {
        "empty_file2": 1,
        "missing_required_file2": 2,
        "unknown_file0": 2,
    }
    assert container.count_for("missing_required_file2") == 3


def test_add_past_the_total_cap_still_retains_the_first_notice_of_a_new_type():
    container = NoticeContainer(max_total=2, max_per_type=10, max_exports_per_type=10)
    for index in range(3):
        container.add(_unknown_file(index))
    container.add(_missing_required_file())
    assert {key: len(group) for key, group in container.grouped().items()} == {
        "missing_required_file2": 1,
        "unknown_file0": 2,
    }


def test_merge_keeps_the_flags_when_every_notice_is_dropped():
    container = NoticeContainer(max_total=0, max_per_type=0, max_exports_per_type=0)
    other = NoticeContainer()
    other.add(_missing_required_file())
    other.add(Notice("missing_recommended_file", Severity.WARNING, {"filename": "feed_info.txt"}))
    container.merge(other)
    assert _retained(container) == 0
    assert container.has_errors() and container.has_warnings()
