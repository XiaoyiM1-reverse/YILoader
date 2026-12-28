#!/usr/bin/env python3
"""Build the RAM-only Lab2-C journal/recovery on-target probe for 3.2-f2.

The probe links the actual SDK core sources.  It is deliberately separate from
the SDHCI path: no owner backend, card read, or Lab2-C acquisition is present.
"""
from project_paths import SDK_ROOT
import hashlib
import os
import re
import struct
import zipfile

import build_lab as lab

b = lab.b
ROOT = b.ROOT
SDK = SDK_ROOT
OUT = ROOT / "out" / "lab2c_journal_probe"
CC = "arm-none-eabi-gcc"
OBJCOPY = "arm-none-eabi-objcopy"
NM = "arm-none-eabi-nm"
OBJDUMP = "arm-none-eabi-objdump"


def write_package(path, image):
    """Write deterministic metadata so rebuilding produces the same package hash."""
    with zipfile.ZipFile(path, "w") as archive:
        for name, data in (("YILOG/", b""), ("M1PLUS.BIN", image)):
            info = zipfile.ZipInfo(name, (2026, 1, 1, 0, 0, 0))
            info.create_system = 3
            info.compress_type = zipfile.ZIP_STORED
            is_dir = name.endswith("/")
            info.external_attr = (
                ((0o040755 if is_dir else 0o100644) << 16)
                | (0x10 if is_dir else 0)
            )
            archive.writestr(info, data)


def symbols_from_nm(text):
    result = {}
    for line in text.splitlines():
        match = re.match(r"^([0-9a-fA-F]+)\s+[A-Za-z]\s+(\S+)$", line)
        if match:
            result[match.group(2)] = int(match.group(1), 16)
    return result


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    for key in ("TEMP", "TMP", "TMPDIR"):
        os.environ[key] = str(OUT)

    src = ROOT / "src"
    elf = OUT / "lab2c_journal_probe.elf"
    listing = OUT / "lab2c_journal_probe.lst"
    map_path = OUT / "lab2c_journal_probe.map"
    body_path = OUT / "lab2c_journal_probe.body.bin"
    sources = [
        src / "boot02_entry.S",
        src / "lab2c_journal_probe.c",
        SDK / "core" / "lc2" / "src" / "m1_lc2_journal.c",
        SDK / "core" / "lc2" / "src" / "m1_lc2_recovery.c",
    ]
    link = [
        "-I" + str(SDK / "core" / "lc2" / "include"),
        "-I" + str(SDK / "core" / "include"),
        "-Wl,-Map," + str(map_path),
        "-T",
        str(b.LINKER_SCRIPT),
    ]
    # Unlike lab.build(), this core needs one compiler-generated CP15 write
    # drain instruction.  Run the same compiler invocation and check that the
    # emitted instruction is exactly that helper, with no other system access.
    b.run(
        [CC, *lab.flags, *link, *map(str, sources), "-o", str(elf)],
        quiet=True,
    )
    b.run([OBJCOPY, "-O", "binary", str(elf), str(body_path)], quiet=True)
    body = body_path.read_bytes()
    if not body or len(body) & 3:
        raise ValueError("invalid body length")

    undefined = b.run([NM, "-u", str(elf)], capture=True, quiet=True).stdout.strip()
    if undefined:
        raise ValueError("unexpected unresolved symbols:\n" + undefined)
    dump = b.run([OBJDUMP, "-d", "-m", "armv5te", str(elf)],
                 capture=True, quiet=True).stdout
    listing.write_text(dump, encoding="utf-8", newline="\n")
    if re.search(r"\b(msr|mrc)\b", dump):
        raise ValueError("probe contains unexpected privileged instructions")
    mcr = [line.strip() for line in dump.splitlines() if re.search(r"\bmcr\b", line)]
    allowed_mcr = re.compile(r"mcr\s+15, 0, r[0-9]+, cr7, cr10, \{4\}$")
    if not mcr or any(not allowed_mcr.search(line) for line in mcr):
        raise ValueError("unexpected CP15 write: " + repr(mcr))

    symbols = symbols_from_nm(
        b.run([NM, "-n", str(elf)], capture=True, quiet=True).stdout
    )
    required = (
        "_start", "main", "yl_entry", "slot", "__image_end",
        "m1_lc2_journal_start", "m1_lc2_journal_append",
        "m1_lc2_recovery_inspect", "m1_lc2_recovery_begin_run",
        "m1_lc2_recovery_mark_collected",
    )
    for name in required:
        if name not in symbols:
            raise ValueError("missing required symbol: " + name)
    slot = symbols["slot"]
    end = symbols["__image_end"]
    area_bytes = end - slot
    size = len(body) + 32
    if not (
        symbols["_start"] == b.ENTRY
        and b.ENTRY < symbols["main"] < slot
        and b.ENTRY < symbols["yl_entry"] < slot
        and slot % 32 == 0
        and slot + area_bytes == end
        and b.ENTRY + len(body) == end
        and size <= min(77488, b.PLUSMAX)
        and end <= b.SAFE_BODY_END + 1
    ):
        raise ValueError("invalid journal probe image layout")

    header = [b.MAGIC, 1, size, b.CACHED_BASE, b.CACHED_ENTRY, 0, b.FOR_F2, 0]
    header[5] = (
        -sum(header) - sum(struct.unpack(f"<{len(body)//4}I", body))
    ) & 0xFFFFFFFF
    image = struct.pack("<8I", *header) + body
    digest = hashlib.sha256(image).hexdigest()
    (OUT / "M1PLUS.BIN").write_bytes(image)
    (OUT / "M1PLUS.sha256.txt").write_text(digest + "  M1PLUS.BIN\n", encoding="ascii")
    write_package(OUT / "YILoader-Lab2C-Journal-Probe.zip", image)
    print(f"image={size} body={len(body)} slot=0x{slot:08x} area={area_bytes}")
    print(f"sha256={digest}")
    print("mode=RAM-only SDK journal/recovery probe; no SDHCI access is present")


if __name__ == "__main__":
    main()
