#!/usr/bin/env python3
"""Decode and assess R1D pre/post-R0 differential reports."""
from __future__ import annotations
import argparse
import json
import struct
import sys
import zlib
from pathlib import Path

MAGIC = 0x46443152
VERSION = 1
SIZE = 2048
R0_SIZE = 712
CAPACITY = 18
R0_PRE = 48
R0_POST = 760
SAMPLES = 1472
SAMPLE_SIZE = 32
TICK_ADDR = 0x415CA5B4
LEVELS = (1_000_000, 4_000_000, 16_000_000)
STATUS_DONE = 2


class R1DiffError(ValueError):
    """Malformed or inconsistent differential report."""


def _snapshot(data: bytes, offset: int) -> dict:
    words = struct.unpack_from("<178I", data, offset)
    return {
        "magic": words[0], "version": words[1], "size": words[2],
        "checksum": words[3], "cpsr_at_entry": words[4],
        "tick_first": words[5], "tick_second": words[6], "tick_spin": words[7],
        "tick_delta": (words[6] - words[5]) & 0xFFFFFFFF,
        "f2_state": words[8], "f2_head": words[9], "f2_count": words[10],
        "f2_busy": words[11], "f2_polls": words[12], "f2_fresh": words[13],
        "f2_good": words[14], "f2_bad": words[15], "f2_plus": words[16],
        "pending_old_way": words[17], "pending_new_way": words[18],
        "mmio_count": words[19],
        "mmio": [{"address": words[20 + i * 2], "value": words[21 + i * 2]}
                 for i in range(15)],
        "idx": list(words[50:178]),
        "checksum_valid": (sum(words) & 0xFFFFFFFF) == 0,
    }


def parse(data: bytes) -> dict:
    if len(data) != SIZE:
        raise R1DiffError(f"size {len(data)}, expected {SIZE}")
    words = struct.unpack("<512I", data)
    if words[0] != MAGIC or words[1] != VERSION or words[2] != SIZE:
        raise R1DiffError("bad R1DF header")
    crc = zlib.crc32(data[:12] + b"\0\0\0\0" + data[16:]) & 0xFFFFFFFF
    if words[3] != crc:
        raise R1DiffError("CRC32 mismatch")
    report = {
        "magic": words[0], "version": words[1], "size": words[2],
        "crc32": words[3], "build_id": words[4],
        "build_id_hex": f"{words[4]:08x}", "cpsr_at_entry": words[5],
        "sample_capacity": words[6], "attempted_count": words[7],
        "completed_count": words[8], "outcome_flags": words[9],
        "tick_addr": words[10], "reserved": words[11],
        "r0_pre": _snapshot(data, R0_PRE), "r0_post": _snapshot(data, R0_POST),
        "samples": [],
    }
    keys = ("stage_id", "phase", "status", "iterations", "tick_before",
            "tick_after", "cpsr_before", "cpsr_after")
    for i in range(CAPACITY):
        values = struct.unpack_from("<8I", data, SAMPLES + i * SAMPLE_SIZE)
        report["samples"].append(dict(zip(keys, values)))
    return report


def assess(report: dict) -> dict:
    errors = []

    def require(condition: bool, label: str) -> None:
        if not condition:
            errors.append(label)

    attempted = report["attempted_count"]
    completed = report["completed_count"]
    flags = report["outcome_flags"]
    entry = report["cpsr_at_entry"]
    require(report["sample_capacity"] == CAPACITY, "sample capacity mismatch")
    require(report["tick_addr"] == TICK_ADDR, "tick address mismatch")
    require(report["reserved"] == 0, "reserved field is nonzero")
    require(attempted <= CAPACITY and completed <= attempted, "counts invalid")
    require(flags in (0, 1, 2), "unknown outcome flags")
    if flags == 0:
        require((entry & 0xC0) == 0, "successful run began with IRQ/FIQ masked")
    for name in ("r0_pre", "r0_post"):
        snap = report[name]
        require(snap["magic"] == 0x31534C59 and snap["version"] == 1 and
                snap["size"] == R0_SIZE, f"{name} header invalid")
        require(snap["checksum_valid"], f"{name} checksum invalid")
        require(snap["tick_spin"] == 1_000_000, f"{name} tick spin mismatch")
        require(snap["mmio_count"] == 15, f"{name} MMIO count mismatch")
        require(snap["cpsr_at_entry"] == entry, f"{name} CPSR mismatch")
    if flags == 0:
        require(attempted == CAPACITY and completed == CAPACITY,
                "successful run must complete all samples")
    elif flags == 1:
        require(bool(entry & 0xC0) and attempted == 0 and completed == 0,
                "entry failure state inconsistent")
        require((entry & 0xC0) != 0, "entry failure without masked IRQ/FIQ")
    else:
        require(attempted == completed + 1, "control failure count inconsistent")

    group_results = []
    for phase, start, phase_value in (("pre", 0, 0), ("post", 9, 1)):
        for level_index, iterations in enumerate(LEVELS):
            indices = range(start + level_index * 3, start + level_index * 3 + 3)
            expected_deltas = []
            for index in indices:
                sample = report["samples"][index]
                should_have_run = index < attempted
                require(sample["stage_id"] == index + 1, f"sample {index + 1} stage id invalid")
                require(sample["phase"] == phase_value, f"sample {index + 1} phase invalid")
                require(sample["iterations"] == iterations,
                        f"sample {index + 1} iteration count invalid")
                if should_have_run:
                    require(sample["status"] in (STATUS_DONE, 3),
                            f"sample {index + 1} status invalid")
                    require((sample["cpsr_before"] & 0xFF) == (entry & 0xFF),
                            f"sample {index + 1} CPSR-before mismatch")
                    if sample["status"] == STATUS_DONE:
                        require((sample["cpsr_after"] & 0xFF) == (entry & 0xFF),
                                f"sample {index + 1} CPSR-after mismatch")
                        expected_deltas.append((sample["tick_after"] -
                                                sample["tick_before"]) & 0xFFFFFFFF)
                else:
                    require(sample["status"] == 0 and
                            all(sample[key] == 0 for key in
                                ("tick_before", "tick_after", "cpsr_before", "cpsr_after")),
                            f"sample {index + 1} unexecuted fields are nonzero")
            group_results.append({
                "phase": phase,
                "iterations": iterations,
                "deltas": expected_deltas,
                "mean": (sum(expected_deltas) / len(expected_deltas)
                         if expected_deltas else None),
            })

    pre_tick = report["r0_pre"]["tick_delta"]
    post_tick = report["r0_post"]["tick_delta"]
    return {
        "build_id_hex": report["build_id_hex"],
        "validation_errors": errors,
        "report_consistent": not errors,
        "groups": group_results,
        "r0_pre_tick_delta": pre_tick,
        "r0_post_tick_delta": post_tick,
        "r0_tick_delta_difference": (post_tick - pre_tick) & 0xFFFFFFFF,
        "interpretation": (
            "Observation only; R0 capture includes a 1,000,000-iteration tick spin "
            "and read-only MMIO/IDX reads. No CPU clock, hardware-write, or R1 "
            "authorization is implied."
        ),
    }


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("report", type=Path)
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    try:
        report = parse(args.report.read_bytes())
        result = {"report": report, "assessment": assess(report)}
    except (OSError, R1DiffError) as exc:
        print(f"invalid R1 differential report: {exc}", file=sys.stderr)
        return 2
    output = result if args.json else result["assessment"]
    print(json.dumps(output, indent=2))
    return 0 if result["assessment"]["report_consistent"] else 2


if __name__ == "__main__":
    raise SystemExit(main())
