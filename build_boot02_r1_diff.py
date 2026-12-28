#!/usr/bin/env python3
"""Build the R1D pre/post R0 read-sequence differential diagnostic."""
from __future__ import annotations
import hashlib, json, os, re, struct
from pathlib import Path
import build_boot02_r0 as r0
import build_boot02_r1_window as builder

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "out" / "boot02_r1_diff"
SOURCES = (ROOT / "src/boot02_entry.S", ROOT / "src/boot02_r1_diff_cpu.S",
           ROOT / "src/boot02_r1_diff.c", ROOT / "src/boot02_r1_diff_capture.c")
HEADER = ROOT / "include/yiloader/r1_diff.h"

def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    inputs = (*SOURCES, HEADER, builder.LINKER_SCRIPT,
              ROOT / "tools/decode_r1_diff.py",
              Path(__file__).resolve(),
              ROOT / "build_boot02_r0.py", ROOT / "build_boot02_r1_window.py")
    digest = hashlib.sha256()
    for p in inputs:
        digest.update(p.relative_to(ROOT).as_posix().encode() + b"\0")
        digest.update(p.read_bytes() + b"\0")
    build_id = digest.hexdigest()[:8]
    temp = OUT / ".tmp"; temp.mkdir(exist_ok=True)
    for key in ("TEMP", "TMP", "TMPDIR"): os.environ[key] = str(temp)
    elf = OUT / "boot02_r1_diff.elf"
    flags = ["-mcpu=arm926ej-s", "-marm", "-mfloat-abi=soft", "-mno-unaligned-access",
             "-std=c11", "-O2", "-Wall", "-Wextra", "-Werror", "-ffreestanding",
             "-fno-builtin", "-fno-common", "-fno-pic", "-fno-pie",
             "-fno-stack-protector", "-ffunction-sections", "-fdata-sections",
             "-fno-strict-aliasing"]
    r0.run([r0.tool("arm-none-eabi-gcc"), *flags, f"-DYL_DIFF_BUILD_ID=0x{build_id}u",
            "-I" + str(ROOT / "include"), "-I" + str(ROOT / "include"), "-nostdlib",
            "-Wl,--build-id=none", "-Wl,--gc-sections", "-Wl,--no-warn-rwx-segments",
            "-Wl,-Map," + str(OUT / "boot02_r1_diff.map"), "-Wl,-T," + str(builder.LINKER_SCRIPT),
            *map(str, SOURCES), str(ROOT / "src/snapshot.c"), "-o", str(elf)])
    body_path = OUT / "boot02_r1_diff.body.bin"
    r0.run([r0.tool("arm-none-eabi-objcopy"), "-O", "binary", str(elf), str(body_path)])
    body = body_path.read_bytes(); total = len(body) + 32
    if not body or len(body) % 4 or total > r0.PLUSMAX or r0.BASE + total > r0.SAFE_BODY_END + 1:
        raise SystemExit(f"image outside validated envelope: {total}")
    listing = r0.run([r0.tool("arm-none-eabi-objdump"), "-d", "-m", "armv5te", str(elf)], capture=True, quiet=True).stdout
    if re.search(r"\bmsr\b", listing, re.I): raise SystemExit("diff probe must not write CPSR")
    symbols_text = r0.run([r0.tool("arm-none-eabi-nm"), "-n", str(elf)], capture=True, quiet=True).stdout
    symbols = {m[2]: int(m[1], 16) for m in re.finditer(r"^([0-9a-fA-F]{8})\s+[A-Za-z]\s+(.+)$", symbols_text, re.M)}
    for name in ("_start", "yl_entry", "yl_diff_busy", "yl_diff_capture_snapshot", "g_diff_report", "__image_end"):
        if name not in symbols: raise SystemExit(f"missing symbol: {name}")
    if symbols["_start"] != r0.ENTRY or symbols["__image_end"] != r0.ENTRY + len(body): raise SystemExit("entry/end mismatch")
    report = symbols["g_diff_report"]
    if report + 2048 != symbols["__image_end"]: raise SystemExit("report must be final file-backed region")
    if r0.run([r0.tool("arm-none-eabi-nm"), "-u", str(elf)], capture=True, quiet=True).stdout.strip(): raise SystemExit("unexpected runtime imports")
    header = [r0.MAGIC,r0.VERSION,total,r0.CACHED_BASE,r0.CACHED_ENTRY,0,r0.FOR_F2,0]
    header[5] = -(sum(header) + sum(struct.unpack(f"<{len(body)//4}I", body))) & 0xFFFFFFFF
    image = struct.pack("<8I", *header) + body
    (OUT / "M1PLUS.BIN").write_bytes(image)
    (OUT / "M1PLUS.sha256.txt").write_text(hashlib.sha256(image).hexdigest()+"  M1PLUS.BIN\n", encoding="ascii")
    with (OUT / "boot02_r1_diff.lst").open("w", encoding="utf-8") as listing_file:
        r0.run([r0.tool("arm-none-eabi-objdump"), "-d", "-s", "-m", "armv5te", str(elf)], stdout=listing_file)
    (OUT / "layout.json").write_text(json.dumps({"report_low":report,"report_uncached":report+0x40000000,"report_size":2048,"image_size":total,"build_id":build_id},indent=2)+"\n",encoding="utf-8")
    print(f"R1D differential image: {total} bytes; sha256: {hashlib.sha256(image).hexdigest()}; build_id: {build_id}")
    return 0

if __name__ == "__main__": raise SystemExit(main())
