#!/usr/bin/env bash
set -euo pipefail

FEED="${1:?usage: diff_unparseable_report_against_upstream.sh FEED.zip [JAR]}"
JAR="${2:-/tmp/gtfs-validator.jar}"
PYTHON="${PYTHON:-python3}"
DATE="${DATE:-}"
DATE_ARGS=()
if [ -n "$DATE" ]; then
  DATE_ARGS=(-d "$DATE")
fi
WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT

PYTHONPATH="${PYTHONPATH:-src}" "$PYTHON" -m gtfs_validator.cli \
  -i "$FEED" -o "$WORK/ours" "${DATE_ARGS[@]}" || true
java -jar "$JAR" -i "$FEED" -o "$WORK/theirs" "${DATE_ARGS[@]}" -svu >/dev/null 2>&1 || true

"$PYTHON" - "$WORK" <<'PY'
import re
import sys
from pathlib import Path

work = Path(sys.argv[1])
VERSION_LINE = re.compile(rb"[^\n]*<span>version [^\n]*\n")


def read(side, name):
    data = (work / side / name).read_bytes()
    if name == "report.json":
        return data[data.index(b'"notices":') :]
    if name == "report.html":
        return VERSION_LINE.sub(b"", data, count=1)
    return data


failed = False
for name in ("report.json", "system_errors.json", "report.html"):
    ours, theirs = read("ours", name), read("theirs", name)
    if ours != theirs:
        failed = True
        at = next(
            (i for i, (a, b) in enumerate(zip(ours, theirs)) if a != b),
            min(len(ours), len(theirs)),
        )
        print(f"{name} differs at byte {at}: ours {len(ours)} bytes, theirs {len(theirs)} bytes")
        print(f"  ours  : {ours[max(0, at - 30) : at + 40]!r}")
        print(f"  theirs: {theirs[max(0, at - 30) : at + 40]!r}")
if failed:
    print("DIVERGENCE: left is ours, right is upstream")
    sys.exit(1)
print("MATCH on report.json notices, system_errors.json and report.html bytes")
PY
