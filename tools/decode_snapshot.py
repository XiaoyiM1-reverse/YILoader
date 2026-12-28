#!/usr/bin/env python3
"""Validate and decode a BOOT-02 R0 snapshot file copied from the SD card."""

from __future__ import annotations

import argparse
import json
import struct
import sys
from pathlib import Path
from typing import Any

MAGIC = 0x31534C59
VERSION = 1
WORD_COUNT = 178
SIZE = WORD_COUNT * 4
MMIO_COUNT = 15
MMIO_WORDS = MMIO_COUNT * 2
IDX_WORDS = 128

F2_FIELDS = (
    "f2_state",
    "f2_head",
    "f2_count",
    "f2_busy",
    "f2_polls",
    "f2_fresh",
    "f2_good",
    "f2_bad",
    "f2_plus",
    "pending_old_way",
    "pending_new_way",
)

MMIO_LABELS = {
    0x30150040: "audio DMA",
    0x301500C0: "audio control",
    0x30150028: "audio",
    0x30150080: "audio",
    0x30150020: "audio",
    0x30150150: "audio",
    0x30150154: "audio",
    0x301900C0: "display layer/control",
    0x301903F0: "display",
    0x30100500: "display",
    0x21A00024: "SDHCI present state",
    0x301B00C4: "JPEG engine low status",
    0x301B10C4: "JPEG engine high status",
    0x30180000: "camera/ISP observation",
    0x3018001C: "camera/ISP observation",
}


class SnapshotError(ValueError):
    """The file is not a valid BOOT-02 R0 v1 snapshot."""


def parse_snapshot(data: bytes) -> dict[str, Any]:
    if len(data) != SIZE:
        raise SnapshotError(f"size is {len(data)}, expected {SIZE}")

    words = struct.unpack(f"<{WORD_COUNT}I", data)
    if sum(words) & 0xFFFFFFFF:
        raise SnapshotError("whole-word checksum mismatch")
    if words[0] != MAGIC:
        raise SnapshotError(f"bad magic {words[0]:#010x}; expected {MAGIC:#010x}")
    if words[1] != VERSION:
        raise SnapshotError(f"unsupported version {words[1]}; expected {VERSION}")
    if words[2] != SIZE:
        raise SnapshotError(f"declared size {words[2]}, expected {SIZE}")

    result: dict[str, Any] = {
        "magic": words[0],
        "version": words[1],
        "size": words[2],
        "checksum": words[3],
        "cpsr_at_entry": words[4],
        "tick_first": words[5],
        "tick_second": words[6],
        "tick_spin": words[7],
    }
    for index, name in enumerate(F2_FIELDS):
        result[name] = words[8 + index]

    result["mmio_count"] = words[19]
    if result["mmio_count"] != MMIO_COUNT:
        raise SnapshotError(
            f"MMIO count is {result['mmio_count']}, expected {MMIO_COUNT}"
        )

    mmio_words = words[20 : 20 + MMIO_WORDS]
    result["mmio"] = [
        {"address": mmio_words[i], "value": mmio_words[i + 1]}
        for i in range(0, MMIO_WORDS, 2)
    ]
    result["idx"] = list(words[50 : 50 + IDX_WORDS])
    return result


def format_snapshot(snapshot: dict[str, Any]) -> str:
    cpsr = snapshot["cpsr_at_entry"]
    lines = [
        "BOOT-02 R0 snapshot (valid checksum)",
        (
            f"CPSR  {cpsr:#010x}  I={((cpsr >> 7) & 1)} "
            f"F={((cpsr >> 6) & 1)} mode={cpsr & 0x1F:#04x}"
        ),
        (
            f"tick  {snapshot['tick_first']} -> {snapshot['tick_second']} "
            f"(volatile loop count {snapshot['tick_spin']})"
        ),
        "",
        "f2 entry window:",
    ]
    for name in F2_FIELDS:
        lines.append(f"  {name:<20} {snapshot[name]:#010x} ({snapshot[name]})")

    lines.extend(("", "MMIO (raw reads, no interpretation of idleness):"))
    for item in snapshot["mmio"]:
        address = item["address"]
        label = MMIO_LABELS.get(address, "unlabelled")
        lines.append(f"  {address:#010x}  {item['value']:#010x}  {label}")

    lines.extend(("", "f2 IDX[0..127] (first 512 bytes):"))
    for row in range(0, IDX_WORDS, 8):
        values = " ".join(f"{value:08x}" for value in snapshot["idx"][row : row + 8])
        lines.append(f"  {row:03d}: {values}")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("snapshot", type=Path, help="copied R0SNAP.BIN")
    parser.add_argument("--json", action="store_true", help="print all fields as JSON")
    args = parser.parse_args(argv)

    try:
        snapshot = parse_snapshot(args.snapshot.read_bytes())
    except (OSError, SnapshotError) as exc:
        print(f"invalid snapshot: {exc}", file=sys.stderr)
        return 2

    if args.json:
        print(json.dumps(snapshot, indent=2, ensure_ascii=False))
    else:
        print(format_snapshot(snapshot))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
