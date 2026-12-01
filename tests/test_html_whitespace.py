"""What Thymeleaf leaves behind when a `th:each` runs zero times, or many.

The golden page in test_html_golden.py pins one feed's report, and every list on
it happens to be non-empty and short. That is exactly the shape these artefacts
hide in, so this file asserts the edges of each loop instead: none, several, and
past the sample cap. Every expectation was measured against the pinned jar on a
probe feed, named in each test.

The rule that emerged, and that these tests hold in place: an empty loop still
emits the text node in front of the element, which ends in that element's own
indentation, so it becomes one blank-looking line. Iterations after the first are
separated by that same indentation for `<li>`, `<tr>` and `<div>` elements, and
not separated at all for `<span>`, which is how Thymeleaf treats inline elements.
An iteration a `th:if` removes leaves the indentation and nothing else.
"""

from __future__ import annotations

from dataclasses import replace

from gtfs_validator.htmlnotices import notice_table
from gtfs_validator.htmlsummary import summary_block
from gtfs_validator.notices import Notice, NoticeContainer, Severity
from test_html_golden import FACTS

FEATURE_URLS = {
    "Route Colors": "https://gtfs.org/getting_started/features/base_add-ons/#route-colors",
    "Headsigns": "https://gtfs.org/getting_started/features/base_add-ons/#headsigns",
}


def test_an_empty_agency_list_keeps_its_indentation_line() -> None:
    """Measured on minimal.zip with a zero-byte agency.txt: the jar's page carries a
    20-space line inside the <ul>, and the two pages are otherwise identical."""
    page = summary_block(replace(FACTS, agencies=[]))
    opening = page.index("                <ul>")
    assert page[opening + 1] == " " * 20
    assert page[opening + 2] == "                </ul>"


def test_an_empty_file_list_keeps_its_indentation_line() -> None:
    """Measured on probe `macfeed_other`, a zip whose wrapper folder is not named
    after the archive, so nothing at all is listed at the root."""
    page = summary_block(replace(FACTS, files=[]))
    opening = page.index("                <ol>")
    assert page[opening + 1] == " " * 20
    assert page[opening + 2] == "                </ol>"


def test_features_are_emitted_back_to_back() -> None:
    """`<span>` is inline, so Thymeleaf drops the whitespace between iterations.

    Measured on a feed with seven features: the jar writes
    `</span><span class="spec-feature">` six times. It holds for features adjacent
    in the map (Route Colors then Headsigns) as much as for ones with skipped
    entries between them, so it is not an artefact of the th:if.
    """
    page = summary_block(
        replace(FACTS, gtfs_features=["Route Colors", "Headsigns"], feature_urls=FEATURE_URLS)
    )
    assert '                    </span><span class="spec-feature">' in page
    assert page.count('                    <span class="spec-feature">') == 1


def test_an_empty_features_list_keeps_its_indentation_line() -> None:
    page = summary_block(replace(FACTS, gtfs_features=[], feature_urls={}))
    opening = page.index("                <div>")
    assert page[opening + 1] == " " * 20


def test_a_report_with_no_notices_keeps_the_loop_indentation() -> None:
    """Measured on a feed the jar reports nothing about: between <tbody> and
    </tbody> there is one 8-space line and nothing else."""
    table = notice_table(NoticeContainer())
    body = table.index("        <tbody>")
    assert table[body + 1] == " " * 8
    assert table[body + 2] == "        </tbody>"


def _sixty_unknown_files() -> list[str]:
    container = NoticeContainer(max_exports_per_type=60)
    for index in range(60):
        container.add(Notice("unknown_file", Severity.INFO, {"filename": f"extra{index}.md"}))
    return notice_table(container)


def test_rows_past_the_cap_are_not_rendered_and_leave_nothing_behind() -> None:
    table = _sixty_unknown_files()
    page = "\n".join(table)
    assert "extra49.md" in page
    assert "extra50.md" not in page
    last_row = len(table) - 1 - table[::-1].index("                                    </tr>")
    assert table[last_row + 1] == "                                </tbody>"


def test_a_code_past_the_cap_names_its_total_and_the_cap() -> None:
    assert (
        "                             <p><span>60</span> affected records, up to "
        "<span>50</span> are displayed below.</p>"
    ) in _sixty_unknown_files()


def test_totals_count_every_notice_including_the_ones_not_retained() -> None:
    container = NoticeContainer(max_per_type=3)
    for index in range(70):
        container.add(Notice("unknown_file", Severity.INFO, {"filename": f"extra{index}.md"}))
    table = notice_table(container)
    assert table[0] == "    <h3><span>70</span> notices reported"
    assert "                    <td >70</td>" in table
    assert "<span>70</span> affected records" in "\n".join(table)


def test_columns_come_only_from_the_rows_the_page_lists() -> None:
    container = NoticeContainer()
    for index in range(50):
        container.add(
            Notice(
                "duplicate_key",
                Severity.ERROR,
                {
                    "filename": "stops.txt",
                    "oldCsvRowNumber": 2,
                    "newCsvRowNumber": index + 3,
                    "fieldName1": "stop_id",
                    "fieldValue1": "S1",
                    "fieldName2": None,
                    "fieldValue2": None,
                },
            )
        )
    container.add(
        Notice(
            "duplicate_key",
            Severity.ERROR,
            {
                "filename": "calendar_dates.txt",
                "oldCsvRowNumber": 2,
                "newCsvRowNumber": 3,
                "fieldName1": "service_id",
                "fieldValue1": "WEEK",
                "fieldName2": "date",
                "fieldValue2": "20260602",
            },
        )
    )
    page = "\n".join(notice_table(container))
    assert "<span>fieldName1</span>" in page
    assert "<span>fieldName2</span>" not in page
