from __future__ import annotations

import zipfile
from pathlib import Path

MANIFEST = "META-INF/MANIFEST.MF"
VERSION_ATTRIBUTE = "Implementation-Version"


def jar_version(jar: Path | str) -> str:
    with zipfile.ZipFile(jar) as archive:
        manifest = archive.read(MANIFEST).decode("utf-8")
    for line in manifest.splitlines():
        name, _, value = line.partition(":")
        if name.strip() == VERSION_ATTRIBUTE and value.strip():
            return value.strip()
    raise SystemExit(f"{jar} has no {VERSION_ATTRIBUTE} in {MANIFEST}")


def bundled_in(jar: Path | str) -> str:
    return f"gtfs-validator {jar_version(jar)}"
