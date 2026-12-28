#!/usr/bin/env python3
"""Decode the little-endian, IEEE CRC32 protected BOOT-02 R1D report."""

from __future__ import annotations

import argparse
import json
import struct
import sys
import zlib
from pathlib import Path
from typing import Any

MAGIC = 0x44543152
VERSION = 1
SAMPLE_CAPACITY = 24
HEADER_SIZE = 48
SAMPLE_SIZE = 28
SIZE = HEADER_SIZE + SAMPLE_CAPACITY * SAMPLE_SIZE
WORD_COUNT = SIZE // 4
TICK_ADDR = 0x415CA5B4
ITERATION_LEVELS = (100_000, 1_000_000, 4_000_000, 16_000_000)
ITERATION_PLAN = tuple(n for n in ITERATION_LEVELS for _ in range(6))
HEADER_FIELDS = (
    "magic", "version", "size", "crc32", "build_id", "cpsr_at_entry",
    "sample_capacity", "attempted_count", "completed_count", "outcome_flags",
    "tick_addr", "busy_fn_addr",
)
SAMPLE_FIELDS = (
    "stage_id", "status", "iterations", "tick_before", "tick_after",
    "cpsr_before", "cpsr_after",
)
STATUS_NAMES = {0: "not_run", 1: "running", 2: "done", 3: "failed"}


class R1TimingError(ValueError):
    """The input is not a complete, supported R1D wire report."""


def report_crc32(data: bytes) -> int:
    """IEEE CRC32 over the complete report with offset 12..15 zeroed."""
    if len(data) != SIZE:
        raise R1TimingError(f"size is {len(data)}, expected {SIZE}")
    return zlib.crc32(data[:12] + b"\0\0\0\0" + data[16:]) & 0xFFFFFFFF


def parse_r1_timing(data: bytes) -> dict[str, Any]:
    """Validate the wire envelope; semantic checks live in the analyzer."""
    if len(data) != SIZE:
        raise R1TimingError(f"size is {len(data)}, expected {SIZE}")
    words = struct.unpack(f"<{WORD_COUNT}I", data)
    if words[0] != MAGIC:
        raise R1TimingError(f"bad magic {words[0]:#010x}; expected {MAGIC:#010x}")
    if words[1] != VERSION:
        raise R1TimingError(f"unsupported version {words[1]}; expected {VERSION}")
    if words[2] != SIZE:
        raise R1TimingError(f"declared size {words[2]}, expected {SIZE}")
    if words[3] != report_crc32(data):
        raise R1TimingError("CRC32 mismatch")
    report = dict(zip(HEADER_FIELDS, words[:12], strict=True))
    report["build_id_hex"] = f"{report['build_id']:08x}"
    report["samples"] = [
        dict(zip(SAMPLE_FIELDS, words[12 + i * 7:19 + i * 7], strict=True))
        for i in range(SAMPLE_CAPACITY)
    ]
    return report


def format_r1_timing(report: dict[str, Any]) -> str:
    lines = [
        "BOOT-02 R1D pure time-base report (valid IEEE CRC32)",
        f"build_id: {report['build_id_hex']}",
        f"CPSR at entry: {report['cpsr_at_entry']:#010x}",
        f"attempted/completed: {report['attempted_count']}/{report['completed_count']}",
        f"outcome_flags: {report['outcome_flags']:#010x}",
        f"tick_addr: {report['tick_addr']:#010x}; busy_fn_addr: {report['busy_fn_addr']:#010x}",
    ]
    for sample in report["samples"]:
        status = STATUS_NAMES.get(sample["status"], f"unknown({sample['status']})")
        delta = (sample["tick_after"] - sample["tick_before"]) & 0xFFFFFFFF
        lines.append(
            f"  stage {sample['stage_id']:2}: {status:8} "
            f"iterations={sample['iterations']} tick={sample['tick_before']}"
            f"->{sample['tick_after']} delta_mod_2_32={delta} "
            f"CPSR={sample['cpsr_before']:#010x}->{sample['cpsr_after']:#010x}"
        )
    lines.append("Envelope validation only; use analyze_r1_timing.py for independent checks.")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("report", type=Path, help="copied R1 timing report")
    parser.add_argument("--json", action="store_true", help="print decoded fields as JSON")
    args = parser.parse_args(argv)
    try:
        report = parse_r1_timing(args.report.read_bytes())
    except (OSError, R1TimingError) as exc:
        print(f"invalid R1 timing report: {exc}", file=sys.stderr)
        return 2
    print(json.dumps(report, indent=2) if args.json else format_r1_timing(report))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
