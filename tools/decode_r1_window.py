#!/usr/bin/env python3
"""Validate and decode a BOOT-02 R1 reversible window report."""

from __future__ import annotations

import argparse
import json
import struct
import sys
from pathlib import Path
from typing import Any

from decode_snapshot import SnapshotError, parse_snapshot

MAGIC = 0x31524C59
VERSION = 1
WORD_COUNT = 222
SIZE = WORD_COUNT * 4
STATE_WORDS = 11
ENTRY_WORD_OFFSET = 44
ENTRY_SNAPSHOT_WORDS = 178

STATE_FIELDS = (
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

SCALAR_FIELDS = (
    ("outcome_flags", 4),
    ("cpsr_at_entry", 5),
    ("cpsr_before_mask", 6),
    ("cpsr_masked_readback", 7),
    ("cpsr_after_wait", 8),
    ("cpsr_after_restore", 9),
    ("cal_chunk_iterations", 10),
    ("cal_tick_before", 11),
    ("cal_tick_after", 12),
    ("cal_target_ticks", 13),
    ("planned_chunks", 14),
    ("planned_wait_ticks", 15),
    ("completed_chunks", 16),
    ("masked_tick_first", 17),
    ("masked_tick_after_first_chunk", 18),
    ("masked_tick_last", 19),
    ("resumed_tick_first", 20),
    ("resumed_tick_second", 21),
)

OUTCOME_BITS = {
    0: "entry_snapshot_bad",
    1: "entry_not_unmasked",
    2: "before_mask_unsafe",
    3: "calibration_bad",
    4: "mask_readback_bad",
    5: "tick_moved_while_masked",
    6: "mask_lost_during_window",
    7: "f2_state_changed_while_masked",
    8: "cpsr_restore_failed",
    9: "tick_did_not_resume",
    10: "planned_wait_too_short",
}
KNOWN_OUTCOME_MASK = sum(1 << bit for bit in OUTCOME_BITS)


class R1WindowError(ValueError):
    """The file is not a valid BOOT-02 R1 window report."""


def outcome_flags_to_dict(flags: int) -> dict[str, bool]:
    return {name: bool(flags & (1 << bit)) for bit, name in OUTCOME_BITS.items()}


def parse_r1_window(data: bytes) -> dict[str, Any]:
    if len(data) != SIZE:
        raise R1WindowError(f"size is {len(data)}, expected {SIZE}")
    words = struct.unpack(f"<{WORD_COUNT}I", data)
    if sum(words) & 0xFFFFFFFF:
        raise R1WindowError("whole-word checksum mismatch")
    if words[0] != MAGIC:
        raise R1WindowError(f"bad magic {words[0]:#010x}; expected {MAGIC:#010x}")
    if words[1] != VERSION:
        raise R1WindowError(f"unsupported version {words[1]}; expected {VERSION}")
    if words[2] != SIZE:
        raise R1WindowError(f"declared size {words[2]}, expected {SIZE}")

    result: dict[str, Any] = {
        "magic": words[0],
        "version": words[1],
        "size": words[2],
        "checksum": words[3],
    }
    for name, index in SCALAR_FIELDS:
        result[name] = words[index]

    result["f2_mask_start"] = dict(
        zip(STATE_FIELDS, words[22 : 22 + STATE_WORDS], strict=True)
    )
    result["f2_mask_end"] = dict(
        zip(STATE_FIELDS, words[33 : 33 + STATE_WORDS], strict=True)
    )

    entry_bytes = struct.pack(
        f"<{ENTRY_SNAPSHOT_WORDS}I", *words[ENTRY_WORD_OFFSET:]
    )
    try:
        result["entry_snapshot"] = parse_snapshot(entry_bytes)
        result["entry_snapshot_error"] = None
    except SnapshotError as exc:
        # A valid outer checksum may deliberately describe a failed run whose
        # embedded R0 sample was rejected. Preserve that evidence for review.
        result["entry_snapshot"] = None
        result["entry_snapshot_error"] = str(exc)
    return result


def format_r1_window(report: dict[str, Any]) -> str:
    flags = report["outcome_flags"]
    lines = [
        "BOOT-02 R1 reversible window report (valid outer checksum)",
        f"firmware outcome flags: {flags:#010x}",
    ]
    if flags:
        for name, raised in outcome_flags_to_dict(flags).items():
            if raised:
                lines.append(f"  raised: {name}")
    else:
        lines.append("  firmware reported no failure bits")
    if flags & ~KNOWN_OUTCOME_MASK:
        lines.append(f"  unknown bits: {flags & ~KNOWN_OUTCOME_MASK:#010x}")

    lines.extend(
        [
            "",
            "CPSR:",
            f"  at entry        {report['cpsr_at_entry']:#010x}",
            f"  before mask     {report['cpsr_before_mask']:#010x}",
            f"  after mask read {report['cpsr_masked_readback']:#010x}",
            f"  after wait      {report['cpsr_after_wait']:#010x}",
            f"  after restore   {report['cpsr_after_restore']:#010x}",
            "",
            "calibration and planned masked interval:",
            (
                f"  chunk iterations {report['cal_chunk_iterations']}; "
                f"tick {report['cal_tick_before']} -> {report['cal_tick_after']}"
            ),
            (
                f"  target {report['cal_target_ticks']} ticks; "
                f"planned {report['planned_chunks']} chunks = "
                f"{report['planned_wait_ticks']} ticks; "
                f"completed {report['completed_chunks']}"
            ),
            (
                f"  tick while masked: {report['masked_tick_first']} -> "
                f"{report['masked_tick_after_first_chunk']} (after first chunk) -> "
                f"{report['masked_tick_last']}"
            ),
            (
                f"  tick after restore: {report['resumed_tick_first']} -> "
                f"{report['resumed_tick_second']}"
            ),
            "",
            "f2 state at mask start -> mask end:",
        ]
    )
    before = report["f2_mask_start"]
    after = report["f2_mask_end"]
    for name in STATE_FIELDS:
        marker = "" if before[name] == after[name] else "  CHANGED"
        lines.append(
            f"  {name:<20} {before[name]:#010x} -> {after[name]:#010x}{marker}"
        )
    if report["entry_snapshot"] is None:
        lines.append("")
        lines.append(
            "embedded R0 entry snapshot: INVALID: "
            + str(report["entry_snapshot_error"])
        )
    else:
        lines.append("")
        lines.append(
            "embedded R0 entry snapshot: valid; tick "
            f"{report['entry_snapshot']['tick_first']} -> "
            f"{report['entry_snapshot']['tick_second']}"
        )
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("report", type=Path, help="copied R1WINDOW.BIN")
    parser.add_argument("--json", action="store_true", help="print all fields as JSON")
    args = parser.parse_args(argv)

    try:
        report = parse_r1_window(args.report.read_bytes())
    except (OSError, R1WindowError) as exc:
        print(f"invalid R1 window report: {exc}", file=sys.stderr)
        return 2

    if args.json:
        print(json.dumps(report, indent=2, ensure_ascii=False))
    else:
        print(format_r1_window(report))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
