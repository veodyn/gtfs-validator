#!/usr/bin/env python3
"""Record what commons-validator actually says about a corpus of URLs and emails.

Usage:
    python tools/build_validator_oracle.py --jar /tmp/gtfs-validator.jar

Upstream calls UrlValidator.getInstance().isValid and
EmailValidator.getInstance().isValid, both bundled inside the validator jar. Our
ports have to agree with them exactly, and commons-validator has quirks that
neither urllib.parse nor a hand-written regex reproduces. Rather than guess at
them, this asks the real implementation and checks the answers in as a fixture,
so tests/test_urls.py and tests/test_emails.py assert measured behaviour.

Re-run only when the corpus grows or the pinned jar changes.
"""

from __future__ import annotations

import argparse
import json
import subprocess
from pathlib import Path

from _jar_version import bundled_in
from _validator_corpus import EMAILS, URLS

ORACLE_SOURCE = Path(__file__).resolve().parent / "_oracle" / "Oracle.java"
TLD_SOURCE = Path(__file__).resolve().parent / "_oracle" / "DumpTlds.java"
OUT = Path(__file__).resolve().parents[1] / "tests/data/validator_oracle.json"
TLD_OUT = Path(__file__).resolve().parents[1] / "src/gtfs_validator/data/tlds.json"


def ask(jar: str, cases: list[tuple[str, str]]) -> dict[str, dict[str, bool]]:
    payload = "".join(f"{kind}\t{value}\n" for kind, value in cases)
    result = subprocess.run(
        ["java", "-cp", jar, str(ORACLE_SOURCE)],
        input=payload,
        capture_output=True,
        text=True,
        check=True,
    )
    verdicts: dict[str, dict[str, bool]] = {"url": {}, "email": {}}
    for line in result.stdout.split("\n"):
        if not line:
            continue
        kind, verdict, value = line.split("\t", 2)
        verdicts[kind][value] = verdict == "true"
    return verdicts


def dump_tlds(jar: str) -> None:
    """Vendor the TLD tables DomainValidator checks a hostname's suffix against.

    Both validators reject a host whose top-level domain is absent from these
    arrays, so a port without them accepts domains upstream rejects: .xyz is
    accepted and .transit is not. The list is frozen at whatever commons-validator
    shipped, and that staleness is the contract rather than something to refresh
    against today's IANA registry.
    """
    result = subprocess.run(
        ["java", "-cp", jar, str(TLD_SOURCE)],
        capture_output=True,
        text=True,
        check=True,
    )
    tables: dict[str, list[str]] = {}
    for line in result.stdout.splitlines():
        table, value = line.split("\t", 1)
        tables.setdefault(table.lower(), []).append(value)

    TLD_OUT.write_text(
        json.dumps(
            {
                "_meta": {
                    "source": "org.apache.commons.validator.routines.DomainValidator, "
                    f"as bundled in {bundled_in(jar)}",
                    "note": "local TLDs apply only when allowLocal is set, which "
                    "upstream never sets",
                },
                **{name: sorted(values) for name, values in tables.items()},
            },
            indent=2,
            sort_keys=True,
        )
        + "\n"
    )
    total = sum(len(v) for k, v in tables.items() if k != "local_tlds")
    print(f"wrote {TLD_OUT} with {total} non-local TLDs")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--jar", required=True, help="the pinned gtfs-validator jar")
    args = parser.parse_args()

    dump_tlds(args.jar)
    cases = [("url", u) for u in URLS] + [("email", e) for e in EMAILS]
    verdicts = ask(args.jar, cases)

    # A value containing a tab or newline would corrupt the wire format, and a
    # dropped case would silently weaken the fixture. Fail loudly instead.
    missing = [v for k, v in cases if v not in verdicts[k]]
    if missing:
        raise SystemExit(f"oracle did not answer for: {missing}")

    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(
        json.dumps(
            {
                "_meta": {
                    "source": "org.apache.commons.validator.routines, "
                    f"as bundled in {bundled_in(args.jar)}",
                    "method": "UrlValidator.getInstance().isValid / "
                    "EmailValidator.getInstance().isValid",
                },
                "url": verdicts["url"],
                "email": verdicts["email"],
            },
            indent=2,
            sort_keys=True,
        )
        + "\n"
    )
    for kind in ("url", "email"):
        accepted = sum(verdicts[kind].values())
        print(f"{kind}: {len(verdicts[kind])} cases, {accepted} accepted")


if __name__ == "__main__":
    main()
