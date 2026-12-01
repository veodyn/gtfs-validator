from __future__ import annotations

from gtfs_validator.container import GEOJSON_FILE
from gtfs_validator.notices import Notice, NoticeContainer, Severity
from gtfs_validator.rules.feedview import FeedView

FEED_INFO_FILE = "feed_info.txt"
TRANSLATIONS_FILE = "translations.txt"
STOPS_FILE = "stops.txt"


def check_conditional_files(view: FeedView, notices: NoticeContainer) -> None:
    _check_feed_info(view, notices)
    _check_stops(view, notices)


def _check_feed_info(view: FeedView, notices: NoticeContainer) -> None:
    if view.dependency_failed(FEED_INFO_FILE) or view.dependency_failed(TRANSLATIONS_FILE):
        return
    if not _has_no_feed_info_entity(view):
        return
    if view.is_missing(TRANSLATIONS_FILE):
        notices.add(
            Notice("missing_recommended_file", Severity.WARNING, {"filename": FEED_INFO_FILE})
        )
    else:
        notices.add(Notice("missing_required_file", Severity.ERROR, {"filename": FEED_INFO_FILE}))


def _has_no_feed_info_entity(view: FeedView) -> bool:
    if view.is_missing(FEED_INFO_FILE):
        return True
    return next(view.rows(FEED_INFO_FILE), None) is None


def _check_stops(view: FeedView, notices: NoticeContainer) -> None:
    if view.is_missing(STOPS_FILE) and view.is_missing(GEOJSON_FILE):
        notices.add(Notice("missing_required_file", Severity.ERROR, {"filename": STOPS_FILE}))
