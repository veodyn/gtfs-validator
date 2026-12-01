from __future__ import annotations

import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from gtfs_validator import cliargs, fetch
from gtfs_validator.cli import main, parse_args

URL = "https://example.com/feed.zip"


@pytest.fixture
def received_headers():
    seen: list[dict[str, str]] = []

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            seen.append({name.lower(): value for name, value in self.headers.items()})
            self.send_response(200)
            self.send_header("Content-Length", "2")
            self.end_headers()
            self.wfile.write(b"PK")

        def log_message(self, *args) -> None:
            pass

    server = HTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{server.server_address[1]}/feed.zip", seen
    server.shutdown()
    server.server_close()


def _headers(*argv: str) -> dict[str, str]:
    return cliargs.http_headers(parse_args(["-u", URL, "-o", "out", *argv]).http_header)


def test_a_header_value_is_split_on_commas_as_jcommander_splits_it():
    assert _headers("--http_header", "X-A: 1,X-B: 2") == {"X-A": "1", "X-B": "2"}


def test_names_and_values_are_trimmed_and_the_last_duplicate_wins():
    assert _headers("--http_header", " X-Dup :  one ", "--http_header", "X-Dup: two") == {
        "X-Dup": "two"
    }


def test_an_empty_value_is_kept():
    assert _headers("--http_header", "X-E:") == {"X-E": ""}


@pytest.mark.parametrize("value", ["", "NoColon", ":value", "Accept: a,b", ",X-A: 1"])
def test_a_header_without_a_name_is_a_usage_error(tmp_path, capsys, value):
    assert main(["-u", URL, "-o", str(tmp_path), "--http_header", value]) == 1
    assert "Invalid --http_header value (expected 'Name: Value'): " in capsys.readouterr().err


def test_a_trailing_comma_adds_no_header():
    assert _headers("--http_header", "X-A: 1,") == {"X-A": "1"}
    assert _headers("--http_header", ",") == {}


def test_the_header_check_comes_after_the_input_and_url_clash(tmp_path, capsys):
    argv = ["-i", "feed.zip", "-u", URL, "-o", str(tmp_path), "--http_header", "NoColon"]
    assert main(argv) == 1
    assert "cannot be provided at the same time" in capsys.readouterr().err


def test_a_schema_only_export_never_reaches_the_header_check(tmp_path):
    assert main(["-n", "-o", str(tmp_path), "--http_header", "NoColon"]) == 0


def test_quiet_is_accepted(tmp_path):
    assert parse_args(["-i", "feed.zip", "-o", str(tmp_path), "-q"]).quiet
    assert parse_args(["-i", "feed.zip", "-o", str(tmp_path), "--quiet"]).quiet


def test_custom_headers_reach_the_server_and_can_replace_the_user_agent(
    tmp_path, received_headers
):
    url, seen = received_headers
    fetch.download(url, tmp_path / "gtfs.zip", "agent/1", {"user-agent": "Mine/1", "X-T": "t"})
    assert seen[0]["user-agent"] == "Mine/1"
    assert seen[0]["x-t"] == "t"


def test_the_default_user_agent_stands_without_a_header(tmp_path, received_headers):
    url, seen = received_headers
    fetch.download(url, tmp_path / "gtfs.zip", "agent/1", {})
    assert seen[0]["user-agent"] == "agent/1"
