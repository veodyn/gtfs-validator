"""The email port is tested against measured commons-validator behaviour.

See tests/test_urls.py for why the oracle exists and how it is produced.
"""

import json
from pathlib import Path

import pytest

from gtfs_validator.fieldtypes.emails import is_valid_email

ORACLE = json.loads((Path(__file__).parent / "data" / "validator_oracle.json").read_text())["email"]


@pytest.mark.parametrize(("value", "expected"), sorted(ORACLE.items()))
def test_matches_commons_validator(value, expected):
    assert is_valid_email(value) is expected


def test_the_oracle_is_not_trivially_one_sided():
    assert set(ORACLE.values()) == {True, False}
    assert len(ORACLE) > 25


def test_surrounding_whitespace_is_rejected_since_commons_validator_1_11():
    assert not is_valid_email(" someone@example.com")
    assert not is_valid_email("someone@example.com ")


def test_the_surprising_cases():
    # A bare TLD is not a domain, and localhost has no TLD at all.
    assert not is_valid_email("someone@com")
    assert not is_valid_email("someone@localhost")
    # Greedy local part means the first @ is not the separator.
    assert not is_valid_email("two@at@example.com")


def test_java_whitespace_is_ascii_only():
    assert is_valid_email("us\xa0er@example.com")
    assert not is_valid_email("someone@example.com\xa0")
    assert not is_valid_email("us er@example.com")


def test_an_ipv6_literal_needs_its_prefix_and_a_valid_address():
    assert is_valid_email("user@[IPv6:2001:db8::1]")
    assert is_valid_email("user@[ipv6:::ffff:1.2.3.4]")
    assert not is_valid_email("user@[::1]")
    assert not is_valid_email("user@[IPv6:1:2:3:4:5:6:7:8:9]")
