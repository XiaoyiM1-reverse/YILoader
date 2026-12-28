#!/usr/bin/env python3
"""Build R1D without changing the existing R0/R1 build paths."""
from __future__ import annotations
import hashlib
import json
import re
import os
import struct
from pathlib import Path
import build_boot02_r0 as r0
import build_boot02_r1_window as builder

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "out" / "boot02_r1_timing"
SOURCES = (
    ROOT / "src/boot02_entry.S",
    ROOT / "src/boot02_r1_timing_cpu.S",
    ROOT / "src/boot02_r1_timing.c",
)
HEADER = ROOT / "include/yiloader/r1_timing.h"


def body_check(elf: Path, body: bytes, nm: str) -> None:
    text = r0.run([nm, "-n", str(elf)], capture=True, quiet=True).stdout
    symbols = {m[2]: int(m[1], 16) for m in re.finditer(
        r"^([0-9a-fA-F]{8})\s+[A-Za-z]\s+(.+)$", text, re.MULTILINE)}
    for name in ("_start", "yl_entry", "yl_timing_busy", "yl_timing_read_cpsr",
                 "g_timing_report", "__image_end"):
        if name not in symbols:
            raise SystemExit(f"missing symbol: {name}")
    end = r0.ENTRY + len(body)
    if symbols["_start"] != r0.ENTRY or symbols["__image_end"] != end:
        raise SystemExit("entry/end mismatch")
    report = symbols["g_timing_report"]
    if not (r0.ENTRY <= report and report + 720 <= end and report % 4 == 0):
        raise SystemExit("report outside file-backed image")
    if r0.run([nm, "-u", str(elf)], capture=True, quiet=True).stdout.strip():
        raise SystemExit("unexpected runtime imports")
    listing = r0.run([r0.tool("arm-none-eabi-objdump"), "-d", "-m", "armv5te", str(elf)],
                     capture=True, quiet=True).stdout
    if re.search(r"\bmsr\b", listing, re.IGNORECASE):
        raise SystemExit("R1D must not write CPSR")
    if "yl_snapshot_capture" in symbols or "yl_r1_mask_irq_fiq" in symbols:
        raise SystemExit("R0/MMIO or masking code linked into R1D")
    (OUT / "layout.json").write_text(json.dumps({
        "report_low": report, "report_uncached": report + 0x40000000,
        "report_size": 720, "busy_fn_addr": symbols["yl_timing_busy"],
        "image_end": end,
    }, indent=2) + "\n", encoding="utf-8")


def main() -> int:
    # Reuse the reviewed compiler/container envelope, not R1's runtime code.
    OUT.mkdir(parents=True, exist_ok=True)
    inputs = (*SOURCES, HEADER, builder.LINKER_SCRIPT, Path(__file__).resolve(),
              ROOT / "build_boot02_r0.py", ROOT / "build_boot02_r1_window.py")
    digest = hashlib.sha256()
    for path in inputs:
        digest.update(path.relative_to(ROOT).as_posix().encode() + b"\0")
        digest.update(path.read_bytes() + b"\0")
    build_id = digest.hexdigest()[:8]
    temp = OUT / ".tmp"
    temp.mkdir(exist_ok=True)
    for key in ("TEMP", "TMP", "TMPDIR"):
        os.environ[key] = str(temp)
    elf = OUT / "boot02_r1_timing.elf"
    body_path = OUT / "boot02_r1_timing.body.bin"
    flags = ["-mcpu=arm926ej-s", "-marm", "-mfloat-abi=soft",
             "-mno-unaligned-access", "-std=c11", "-O2", "-Wall", "-Wextra",
             "-Werror", "-ffreestanding", "-fno-builtin", "-fno-common",
             "-fno-pic", "-fno-pie", "-fno-stack-protector",
             "-ffunction-sections", "-fdata-sections", "-fno-strict-aliasing"]
    r0.run([r0.tool("arm-none-eabi-gcc"), *flags,
            "-DYL_TIMING_BUILD_ID=0x" + build_id + "u", "-I" + str(ROOT / "include"),
            "-nostdlib", "-Wl,--build-id=none", "-Wl,--gc-sections",
            "-Wl,--no-warn-rwx-segments", "-Wl,-Map," + str(OUT / "boot02_r1_timing.map"),
            "-Wl,-T," + str(builder.LINKER_SCRIPT), *map(str, SOURCES), "-o", str(elf)])
    r0.run([r0.tool("arm-none-eabi-objcopy"), "-O", "binary", str(elf), str(body_path)])
    body = body_path.read_bytes()
    total = len(body) + 32
    if not body or len(body) % 4 or total > r0.PLUSMAX or r0.BASE + total > r0.SAFE_BODY_END + 1:
        raise SystemExit("image outside validated envelope")
    body_check(elf, body, r0.tool("arm-none-eabi-nm"))
    header = [r0.MAGIC, r0.VERSION, total, r0.CACHED_BASE, r0.CACHED_ENTRY, 0, r0.FOR_F2, 0]
    header[5] = -(sum(header) + sum(struct.unpack(f"<{len(body)//4}I", body))) & 0xFFFFFFFF
    image = struct.pack("<8I", *header) + body
    (OUT / "M1PLUS.BIN").write_bytes(image)
    image_hash = hashlib.sha256(image).hexdigest()
    (OUT / "M1PLUS.sha256.txt").write_text(image_hash + "  M1PLUS.BIN\n", encoding="ascii")
    with (OUT / "boot02_r1_timing.lst").open("w", encoding="utf-8") as stream:
        r0.run([r0.tool("arm-none-eabi-objdump"), "-d", "-s", "-m", "armv5te", str(elf)], stdout=stream)
    print(f"R1D image: {total} bytes; sha256: {image_hash}")
    (OUT / "build_id.json").write_text(json.dumps({
        "build_id": build_id, "source_sha256": digest.hexdigest(),
        "inputs": [p.relative_to(ROOT).as_posix() for p in inputs],
    }, indent=2) + "\n", encoding="utf-8")
    print(f"R1D build_id: {build_id}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
