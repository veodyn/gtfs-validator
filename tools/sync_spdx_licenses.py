#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import zipfile
from pathlib import Path

RESOURCE = "spdx/licenses.json"
OUTPUT = Path(__file__).resolve().parents[1] / "src/gtfs_validator/data/spdx_licenses.json"


def read_bundled_list(jar: Path) -> dict:
    with zipfile.ZipFile(jar) as archive:
        return json.loads(archive.read(RESOURCE).decode("utf-8"))


def deprecated_by_license_id(bundled: dict) -> dict[str, bool]:
    return {
        entry["licenseId"]: bool(entry["isDeprecatedLicenseId"]) for entry in bundled["licenses"]
    }


def render(bundled: dict) -> str:
    payload = {
        "_meta": {
            "generator": "tools/sync_spdx_licenses.py",
            "source": f"{RESOURCE}, as bundled in the pinned gtfs-validator CLI jar",
            "licenseListVersion": bundled["licenseListVersion"],
        },
        "deprecated_by_license_id": deprecated_by_license_id(bundled),
    }
    return json.dumps(payload, indent=2, ensure_ascii=False) + "\n"


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--jar", required=True, type=Path, help="the pinned upstream CLI jar")
    args = parser.parse_args()
    bundled = read_bundled_list(args.jar)
    OUTPUT.write_text(render(bundled), encoding="utf-8")
    licenses = deprecated_by_license_id(bundled)
    print(
        f"wrote {OUTPUT.relative_to(OUTPUT.parents[3])}: "
        f"{len(licenses)} ids, {sum(licenses.values())} deprecated, "
        f"list {bundled['licenseListVersion']}"
    )


if __name__ == "__main__":
    main()
