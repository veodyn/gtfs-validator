from __future__ import annotations

import sys
import zipfile
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))

from _jar_version import jar_version


def _jar_with_manifest(path: Path, manifest: str) -> Path:
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("META-INF/MANIFEST.MF", manifest)
    return path


def test_the_version_is_read_from_the_jar_manifest(tmp_path: Path) -> None:
    jar = _jar_with_manifest(
        tmp_path / "cli.jar",
        "Manifest-Version: 1.0\r\nImplementation-Title: gtfs-validator\r\n"
        "Implementation-Version: 9.0.0\r\nMain-Class: x.Main\r\n",
    )
    assert jar_version(jar) == "9.0.0"


def test_a_jar_without_an_implementation_version_is_refused(tmp_path: Path) -> None:
    jar = _jar_with_manifest(tmp_path / "cli.jar", "Manifest-Version: 1.0\n")
    with pytest.raises(SystemExit, match="Implementation-Version"):
        jar_version(jar)
