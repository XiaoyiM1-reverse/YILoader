#!/usr/bin/env python3
"""Build BOOT-02 R0, the returnable read-only snapshot probe for 3.2-f2."""

from __future__ import annotations

import hashlib
import os
import re
import shutil
import struct
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "out" / "boot02_r0"
SOURCES = (
    ROOT / "src" / "boot02_entry.S",
    ROOT / "src" / "boot02_access.c",
    ROOT / "src" / "boot02_probe.c",
    ROOT / "src" / "snapshot.c",
)
LINKER_SCRIPT = ROOT / "linker" / "boot02_r0.ld"
INCLUDE_DIR = ROOT / "include"

BASE = 0x015DA000
ENTRY = BASE + 0x20
CACHED_BASE = 0xC15DA000
CACHED_ENTRY = CACHED_BASE + 0x20
MAGIC = 0x4C50314D          # "M1PL"
VERSION = 1
FOR_F2 = 0x32662D32         # "2-f2"
PLUSMAX = 0xFD000
SAFE_BODY_END = 0x015FEFFF


def run(
    args: list[str],
    *,
    capture: bool = False,
    quiet: bool = False,
    stdout: object | None = None,
) -> subprocess.CompletedProcess[str]:
    if not quiet:
        print("+", " ".join(args))
    return subprocess.run(
        args,
        check=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        capture_output=capture,
        stdout=stdout,
    )


def tool(name: str) -> str:
    found = shutil.which(name)
    if not found:
        raise SystemExit(f"tool not found on PATH: {name}")
    return found


def body_check(elf: Path, body: bytes, nm: str) -> None:
    symbols = run([nm, "-n", str(elf)], capture=True, quiet=True).stdout.splitlines()
    wanted: dict[str, int] = {}
    for line in symbols:
        match = re.match(r"^([0-9a-fA-F]{8})\s+([A-Za-z])\s+(.+)$", line)
        if match:
            wanted[match.group(3)] = int(match.group(1), 16)
    for name in ("_start", "yl_entry", "yl_snapshot_capture", "g_snapshot", "__image_end"):
        if name not in wanted:
            raise SystemExit(f"missing required symbol: {name}")
    if wanted["_start"] != ENTRY:
        raise SystemExit(f"_start is {wanted['_start']:#x}, expected {ENTRY:#x}")
    if wanted["__image_end"] != BASE + 0x20 + len(body):
        raise SystemExit("__image_end does not match the binary body length")
    if wanted["g_snapshot"] < ENTRY or wanted["g_snapshot"] >= BASE + 0x20 + len(body):
        raise SystemExit("g_snapshot is outside the loaded payload")
    undefined = run([nm, "-u", str(elf)], capture=True, quiet=True).stdout.strip()
    if undefined:
        raise SystemExit("ELF unexpectedly needs external runtime symbols:\n" + undefined)


def main() -> int:
    gcc = tool("arm-none-eabi-gcc")
    objcopy = tool("arm-none-eabi-objcopy")
    objdump = tool("arm-none-eabi-objdump")
    nm = tool("arm-none-eabi-nm")

    OUT.mkdir(parents=True, exist_ok=True)
    # Keep compiler intermediates inside this generated-output directory. On
    # Windows the per-user temp ACL can be unreadable from a confined process.
    temp_dir = OUT / ".tmp"
    temp_dir.mkdir(exist_ok=True)
    os.environ["TEMP"] = str(temp_dir)
    os.environ["TMP"] = str(temp_dir)
    os.environ["TMPDIR"] = str(temp_dir)
    elf = OUT / "boot02_r0.elf"
    body_path = OUT / "boot02_r0.body.bin"
    listing = OUT / "boot02_r0.lst"
    map_path = OUT / "boot02_r0.map"
    final = OUT / "M1PLUS.BIN"

    common = [
        "-mcpu=arm926ej-s",
        "-marm",
        "-mfloat-abi=soft",
        "-mno-unaligned-access",
    ]
    cflags = [
        "-std=c11",
        "-O2",
        "-Wall",
        "-Wextra",
        "-Werror",
        "-ffreestanding",
        "-fno-builtin",
        "-fno-common",
        "-fno-pic",
        "-fno-pie",
        "-fno-stack-protector",
        "-ffunction-sections",
        "-fdata-sections",
    ]
    run(
        [
            gcc,
            *common,
            *cflags,
            "-I" + str(INCLUDE_DIR),
            "-nostdlib",
            "-Wl,--build-id=none",
            "-Wl,--gc-sections",
            "-Wl,--no-warn-rwx-segments",
            "-Wl,-Map," + str(map_path),
            "-Wl,-T," + str(LINKER_SCRIPT),
            *[str(source) for source in SOURCES],
            "-o",
            str(elf),
        ]
    )
    run([objcopy, "-O", "binary", str(elf), str(body_path)])
    body = body_path.read_bytes()
    if not body or len(body) & 3:
        raise SystemExit("invalid body length")

    body_check(elf, body, nm)

    total = 32 + len(body)
    if total < 64 or total > PLUSMAX or (self_end := BASE + total) > SAFE_BODY_END + 1:
        raise SystemExit(f"total length outside the validated envelope: {total:#x}")

    header = [MAGIC, VERSION, total, CACHED_BASE, CACHED_ENTRY, 0, FOR_F2, 0]
    words = list(struct.unpack(f"<{len(body) // 4}I", body))
    header[5] = -(sum(header) + sum(words)) & 0xFFFFFFFF
    if sum(header + words) & 0xFFFFFFFF:
        raise AssertionError("checksum construction failed")
    if not (
        CACHED_ENTRY >= CACHED_BASE + 32
        and CACHED_ENTRY < CACHED_BASE + total
        and CACHED_ENTRY % 4 == 0
    ):
        raise AssertionError("entry outside loader's accepted range")
    if header[4] & 0xC0000000 != 0xC0000000:
        raise AssertionError("stale cache alias entry is not in the high cached region")

    image = struct.pack("<8I", *header) + body
    final.write_bytes(image)
    digest = hashlib.sha256(image).hexdigest()
    (OUT / "M1PLUS.sha256.txt").write_text(digest + "  M1PLUS.BIN\n", encoding="ascii")
    with listing.open("w", encoding="utf-8", newline="\n") as stream:
        run([objdump, "-d", "-s", "-m", "armv5te", str(elf)], stdout=stream)

    print(f"body:  {len(body)} bytes")
    print(f"total: {total} bytes (ends at {self_end:#010x})")
    print(f"entry: {CACHED_ENTRY:#010x} (low view {ENTRY:#010x})")
    print(f"sha256: {digest}")
    print(f"output: {final}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
