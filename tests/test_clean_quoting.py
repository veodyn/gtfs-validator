from __future__ import annotations

import pytest

from gtfs_validator import columncap, csvquoting, javareader
from gtfs_validator.csvparse import parse_table
from gtfs_validator.javaio import JavaInputStream, io_error
from gtfs_validator.notices import NoticeContainer

NEVER_CLEAN = staticmethod(lambda line: False)


class _Stream(JavaInputStream):
    def __init__(self, data: bytes, fails_at_end: bool) -> None:
        self._data = data
        self._fails_at_end = fails_at_end

    def jread(self, size: int) -> bytes:
        chunk, self._data = self._data[:size], self._data[size:]
        if not chunk and self._fails_at_end:
            raise io_error("boom")
        return chunk

    def available(self) -> int:
        return len(self._data)


class _Feed:
    def __init__(self, text: str, fails_at_end: bool) -> None:
        self._text = text
        self._fails_at_end = fails_at_end

    def open_table(self, _filename: str) -> _Stream:
        return _Stream(self._text.encode(), self._fails_at_end)


def _parse(
    text: str, cap: int = 4096, fails_at_end: bool = False
) -> tuple[list[dict], list[tuple[str, dict]]]:
    notices = NoticeContainer()
    feed = _Feed(text, fails_at_end)
    rows = list(parse_table(feed, "agency.txt", notices, max_chars_per_column=cap))
    return rows, [(notice.code, notice.context) for notice in notices.in_order()]


@pytest.mark.parametrize(
    "text",
    [
        '"a","b"\n"1","2"\n"3"',
        '"a","b"\r\n"1","2"\r\n"3","4"\r\nx',
        'a,b\n1," padded "\n 2 ,"x"\n',
        'a,b\n"with,comma","é"\n"",""\n',
        'a,b\n"line\nbreak","z"\r\n"1","2"\r\n"3","4"',
        'a\r\n"longer value"\r\nbc\r\n',
        'a,b\r\n"x,y","longer value"\r\n1,bc\r\n',
        'a,b\n"doubled ""quote""","2"\n"1","2"\n',
        'a,b\n"1" ,"2"\n "1","2"\n',
        'a,b\n"stray"x,"2"\n"1","2"\n',
    ],
)
@pytest.mark.parametrize("cap", [4096, 9, columncap.UNLIMITED])
@pytest.mark.parametrize("buffer_units", [8, 1 << 20])
@pytest.mark.parametrize("fails_at_end", [False, True])
def test_the_clean_line_shortcut_changes_nothing(
    monkeypatch, text, cap, buffer_units, fails_at_end
):
    monkeypatch.setattr(javareader, "UNIVOCITY_BUFFER_UNITS", buffer_units)
    with_shortcut = _parse(text, cap, fails_at_end)
    monkeypatch.setattr(columncap, "is_cleanly_quoted", NEVER_CLEAN)
    monkeypatch.setattr(csvquoting, "is_cleanly_quoted", NEVER_CLEAN)
    assert _parse(text, cap, fails_at_end) == with_shortcut


def test_only_the_line_at_the_buffer_edge_is_scanned_character_by_character(monkeypatch):
    examined = []
    monkeypatch.setattr(
        columncap.ColumnCapScanner,
        "_examine",
        lambda self, line, boundaries: examined.append(line),
    )
    rows, _ = _parse('"a","b"\n"1","2"\n"3",4\n')
    assert [row["b"] for row in rows] == ["2", "4"]
    assert examined == ['"3",4\n']
