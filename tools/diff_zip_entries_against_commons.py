from __future__ import annotations

import argparse
import bz2
import hashlib
import random
import struct
import subprocess
import sys
import tempfile
import zipfile
import zlib
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from gtfs_validator.error_ids import AppError
from gtfs_validator.javaio import JavaStreamError
from gtfs_validator.zipentry import open_zip_entry

ORACLE = Path(__file__).resolve().parent / "_oracle" / "ZipEntryReads.java"
FIXTURES = Path(__file__).resolve().parent.parent / "tests" / "fixtures" / "zipmethods"
READ_SIZE = 8192
LOCAL = b"PK\x03\x04"
CENTRAL = b"PK\x01\x02"


def _payloads(archive: Path) -> list[tuple[int, int, bytes]]:
    raw = archive.read_bytes()
    found = []
    with zipfile.ZipFile(archive) as source:
        for info in source.infolist():
            name_length, extra_length = struct.unpack_from("<HH", raw, info.header_offset + 26)
            start = info.header_offset + 30 + name_length + extra_length
            found.append(
                (info.compress_type, info.flag_bits, raw[start : start + info.compress_size])
            )
    return found


def _csv(rows: int, seed: int) -> bytes:
    generator = random.Random(seed)  # noqa: S311
    lines = [b"stop_id,stop_name,stop_lat,stop_lon"]
    for row in range(rows):
        name = "".join(generator.choice("abcdefgh ") for _ in range(generator.randint(3, 20)))
        lat = generator.uniform(40, 41)
        lines.append(f"S{row},{name},{lat:.6f},-74.{row % 1000:03d}".encode())
    return b"\n".join(lines) + b"\n"


def sources() -> list[tuple[str, int, int, bytes]]:
    found = []
    for archive in sorted(FIXTURES.glob("*.zip")):
        for index, (method, flags, payload) in enumerate(_payloads(archive)):
            found.append((f"{archive.stem}-{index}", method, flags, payload))
    for rows in (40, 3000, 30000):
        body = _csv(rows, rows)
        found.append((f"bzip2-{rows}", zipfile.ZIP_BZIP2, 0, bz2.compress(body, 1)))
        deflater = zlib.compressobj(6, zlib.DEFLATED, -zlib.MAX_WBITS)
        found.append(
            (f"deflate-{rows}", zipfile.ZIP_DEFLATED, 0, deflater.compress(body) + deflater.flush())
        )
    return found


def mutate(payload: bytes, generator: random.Random) -> bytes:
    data = bytearray(payload)
    kind = generator.randrange(4)
    if kind == 0 and data:
        for _ in range(generator.randint(1, 3)):
            data[generator.randrange(len(data))] ^= 1 << generator.randrange(8)
    elif kind == 1 and data:
        data = data[: generator.randrange(len(data))]
    elif kind == 2 and data:
        start = generator.randrange(len(data))
        data[start : start + generator.randint(1, 16)] = bytes(generator.randint(1, 16))
    elif data:
        data[generator.randrange(len(data))] = generator.randrange(256)
    return bytes(data)


def build(entries: list[tuple[str, int, int, bytes]], target: Path) -> None:
    with zipfile.ZipFile(target, "w") as archive:
        for name, _, _, payload in entries:
            archive.writestr(name, payload)
    raw = bytearray(target.read_bytes())
    patches = {name.encode(): (method, flags) for name, method, flags, _ in entries}
    for signature, name_at, method_at, flags_at, length_at in (
        (LOCAL, 30, 8, 6, 26),
        (CENTRAL, 46, 10, 8, 28),
    ):
        offset = raw.find(signature)
        while offset >= 0:
            length = struct.unpack_from("<H", raw, offset + length_at)[0]
            name = bytes(raw[offset + name_at : offset + name_at + length])
            if name in patches:
                method, flags = patches[name]
                struct.pack_into("<H", raw, offset + method_at, method)
                struct.pack_into("<H", raw, offset + flags_at, flags)
            offset = raw.find(signature, offset + 4)
    target.write_bytes(bytes(raw))


def oracle(archive: Path, jar: str, classes: Path) -> dict[str, str]:
    result = subprocess.run(
        ["java", "-cp", f"{jar}:{classes}", "ZipEntryReads", "digest", str(archive)],
        check=True,
        capture_output=True,
        text=True,
    )
    return dict(line.split("\t", 1) for line in result.stdout.splitlines())


def ours(archive: Path) -> dict[str, str]:
    found = {}
    with zipfile.ZipFile(archive) as source:
        infos = source.infolist()
    for info in infos:
        try:
            stream = open_zip_entry(archive, info, info.filename)
        except AppError as error:
            found[info.filename] = "OPEN\t" + str(error)
            continue
        digest = hashlib.sha256()
        total = 0
        status = "END"
        try:
            while chunk := stream.jread(READ_SIZE):
                digest.update(chunk)
                total += len(chunk)
        except JavaStreamError as failure:
            message = "null" if failure.java_message is None else failure.java_message
            status = f"FAIL\t{failure.java_class}: {message}"
        finally:
            stream.close()
        found[info.filename] = f"{status}\t{total}\t{digest.hexdigest()}"
    return found


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--jar", required=True)
    parser.add_argument("--mutations", type=int, default=40)
    parser.add_argument("--seed", type=int, default=1)
    arguments = parser.parse_args()
    generator = random.Random(arguments.seed)  # noqa: S311
    entries = []
    for name, method, flags, payload in sources():
        entries.append((name, method, flags, payload))
        for index in range(arguments.mutations):
            entries.append((f"{name}-m{index}", method, flags, mutate(payload, generator)))
    failures = 0
    with tempfile.TemporaryDirectory() as work:
        classes = Path(work) / "classes"
        subprocess.run(
            ["javac", "-cp", arguments.jar, "-d", str(classes), str(ORACLE)],
            check=True,
            capture_output=True,
        )
        archive = Path(work) / "entries.zip"
        build(entries, archive)
        expected = oracle(archive, arguments.jar, classes)
        actual = ours(archive)
    for name, _, _, _ in entries:
        if expected.get(name) != actual.get(name):
            failures += 1
            print(f"{name}\n  commons: {expected.get(name)}\n  ours:    {actual.get(name)}")
    print(f"{len(entries) - failures}/{len(entries)} entries agree")
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
