#!/usr/bin/env python3
"""Build BOOT-02 R1, the reversible bounded interrupt-mask window probe."""

from __future__ import annotations

import hashlib
import os
import re
import struct
import sys
from pathlib import Path

import build_boot02_r0 as r0

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "out" / "boot02_r1_window"
SOURCES = (
    ROOT / "src" / "boot02_entry.S",
    ROOT / "src" / "boot02_r1_cpu.S",
    ROOT / "src" / "boot02_access.c",
    ROOT / "src" / "boot02_r1_window.c",
    ROOT / "src" / "snapshot.c",
)
LINKER_SCRIPT = ROOT / "linker" / "boot02_r0.ld"
INCLUDE_DIR = ROOT / "include"

BASE = r0.BASE
ENTRY = r0.ENTRY
CACHED_BASE = r0.CACHED_BASE
CACHED_ENTRY = r0.CACHED_ENTRY
MAGIC = r0.MAGIC
VERSION = r0.VERSION
FOR_F2 = r0.FOR_F2
PLUSMAX = r0.PLUSMAX
SAFE_BODY_END = r0.SAFE_BODY_END


def body_check(elf: Path, body: bytes, nm: str) -> None:
    symbols = r0.run([nm, "-n", str(elf)], capture=True, quiet=True).stdout.splitlines()
    wanted: dict[str, int] = {}
    for line in symbols:
        match = re.match(r"^([0-9a-fA-F]{8})\s+([A-Za-z])\s+(.+)$", line)
        if match:
            wanted[match.group(3)] = int(match.group(1), 16)
    required = (
        "_start",
        "yl_entry",
        "yl_snapshot_capture",
        "g_r1_report",
        "yl_r1_busy_chunk",
        "yl_r1_read_cpsr",
        "yl_r1_mask_irq_fiq",
        "yl_r1_restore_cpsr",
        "__image_end",
    )
    for name in required:
        if name not in wanted:
            raise SystemExit(f"missing required symbol: {name}")
    if wanted["_start"] != ENTRY:
        raise SystemExit(f"_start is {wanted['_start']:#x}, expected {ENTRY:#x}")
    if wanted["__image_end"] != BASE + 0x20 + len(body):
        raise SystemExit("__image_end does not match the binary body length")
    if not (ENTRY <= wanted["g_r1_report"] < BASE + 0x20 + len(body)):
        raise SystemExit("g_r1_report is outside the loaded payload")
    undefined = r0.run([nm, "-u", str(elf)], capture=True, quiet=True).stdout.strip()
    if undefined:
        raise SystemExit("ELF unexpectedly needs external runtime symbols:\n" + undefined)


def main() -> int:
    gcc = r0.tool("arm-none-eabi-gcc")
    objcopy = r0.tool("arm-none-eabi-objcopy")
    objdump = r0.tool("arm-none-eabi-objdump")
    nm = r0.tool("arm-none-eabi-nm")

    OUT.mkdir(parents=True, exist_ok=True)
    temp_dir = OUT / ".tmp"
    temp_dir.mkdir(exist_ok=True)
    os.environ["TEMP"] = str(temp_dir)
    os.environ["TMP"] = str(temp_dir)
    os.environ["TMPDIR"] = str(temp_dir)
    elf = OUT / "boot02_r1_window.elf"
    body_path = OUT / "boot02_r1_window.body.bin"
    listing = OUT / "boot02_r1_window.lst"
    map_path = OUT / "boot02_r1_window.map"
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
    r0.run(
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
    r0.run([objcopy, "-O", "binary", str(elf), str(body_path)])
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
        raise AssertionError("entry is not in the high cached region")

    image = struct.pack("<8I", *header) + body
    final.write_bytes(image)
    digest = hashlib.sha256(image).hexdigest()
    (OUT / "M1PLUS.sha256.txt").write_text(digest + "  M1PLUS.BIN\n", encoding="ascii")
    with listing.open("w", encoding="utf-8", newline="\n") as stream:
        r0.run([objdump, "-d", "-s", "-m", "armv5te", str(elf)], stdout=stream)

    print(f"body:  {len(body)} bytes")
    print(f"total: {total} bytes (ends at {self_end:#010x})")
    print(f"entry: {CACHED_ENTRY:#010x} (low view {ENTRY:#010x})")
    print(f"sha256: {digest}")
    print(f"output: {final}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
