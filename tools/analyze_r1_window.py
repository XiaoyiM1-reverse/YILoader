#!/usr/bin/env python3
"""Independently derive the observations in a BOOT-02 R1 window report.

The firmware's outcome flags are evidence, not authority: every criterion is
recomputed here from the raw report.  Success only means this reversible
masked interval behaved as designed.  It does not authorize a hardware-silence
write and does not prove the OS is safe to reuse after the pause.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from decode_r1_window import (
    KNOWN_OUTCOME_MASK,
    R1WindowError,
    STATE_FIELDS,
    outcome_flags_to_dict,
    parse_r1_window,
)

CHUNK_ITERATIONS = 1_000_000
MAX_CAL_TICKS = 500
MAX_CHUNKS = 600
MIN_WAIT_TICKS = 10_000


def assess_r1_window(report: dict[str, Any]) -> dict[str, Any]:
    entry = report["entry_snapshot"]
    cpsr_entry = report["cpsr_at_entry"]
    before = report["cpsr_before_mask"]
    masked = report["cpsr_masked_readback"]
    held = report["cpsr_after_wait"]
    restored = report["cpsr_after_restore"]
    flags = report["outcome_flags"]
    delta = (report["cal_tick_after"] - report["cal_tick_before"]) & 0xFFFFFFFF
    target = report["cal_target_ticks"]
    planned = report["planned_chunks"]
    planned_ticks = report["planned_wait_ticks"]

    expected_chunks = (target + delta - 1) // delta if delta else 0
    entry_snapshot_ok = (
        entry is not None
        and entry["cpsr_at_entry"] == cpsr_entry
        and entry["tick_spin"] == CHUNK_ITERATIONS
    )
    cpsr_entry_unmasked = (cpsr_entry & 0xC0) == 0
    cpsr_before_safe = (
        (before & 0xC0) == 0 and (before & 0xFF) == (cpsr_entry & 0xFF)
    )
    calibration_ok = (
        report["cal_chunk_iterations"] == CHUNK_ITERATIONS
        and 0 < delta <= MAX_CAL_TICKS
        and 0 < planned <= MAX_CHUNKS
        and planned == expected_chunks
        and planned_ticks == delta * planned
        and target >= MIN_WAIT_TICKS
        and planned_ticks >= target
    )
    tick_frozen = (
        report["masked_tick_first"]
        == report["masked_tick_after_first_chunk"]
        == report["masked_tick_last"]
    )
    mask_readback_ok = (masked & 0xC0) == 0xC0
    mask_held = (held & 0xC0) == 0xC0
    f2_unchanged = all(
        report["f2_mask_start"][name] == report["f2_mask_end"][name]
        for name in STATE_FIELDS
    )
    restore_readback_ok = (restored & 0xFF) == (before & 0xFF)
    tick_resumed = report["resumed_tick_second"] != report["resumed_tick_first"]
    completed_ok = report["completed_chunks"] == planned and planned > 0
    outcome_known = (flags & ~KNOWN_OUTCOME_MASK) == 0
    firmware_success = flags == 0

    criteria = {
        "entry_snapshot_valid_and_matches": entry_snapshot_ok,
        "cpsr_entry_unmasked": cpsr_entry_unmasked,
        "cpsr_before_mask_safe": cpsr_before_safe,
        "calibration_and_plan_consistent": calibration_ok,
        "planned_wait_at_least_10k_ticks": (
            target >= MIN_WAIT_TICKS and planned_ticks >= MIN_WAIT_TICKS
        ),
        "all_planned_chunks_completed": completed_ok,
        "mask_readback_i_f_set": mask_readback_ok,
        "mask_held_through_wait": mask_held,
        "tick_frozen_during_window": tick_frozen,
        "f2_state_unchanged_while_masked": f2_unchanged,
        "cpsr_restored": restore_readback_ok,
        "tick_resumed_after_restore": tick_resumed,
        "outcome_bits_known": outcome_known,
        "firmware_reported_success": firmware_success,
    }
    observed_success = all(criteria.values())

    return {
        **criteria,
        "calibration_tick_delta_mod_2_32": delta,
        "expected_planned_chunks": expected_chunks,
        "outcome_flags": outcome_flags_to_dict(flags),
        "unknown_outcome_bits": flags & ~KNOWN_OUTCOME_MASK,
        # This is intentionally not named "takeover allowed".
        "r1_reversible_window_observed_success": observed_success,
        "authorizes_hardware_write": False,
    }


def format_assessment(report: dict[str, Any], assessment: dict[str, Any]) -> str:
    lines = [
        "BOOT-02 R1 independent observations",
        "Recomputed from the report, not copied from its firmware outcome bits:",
    ]
    for name, value in assessment.items():
        if isinstance(value, bool):
            lines.append(f"  {name}: {value}")
    lines.extend(
        [
            (
                "observed success: "
                f"{assessment['r1_reversible_window_observed_success']}"
            ),
            "",
            "This only judges the reversible, time-bounded CPU mask window.",
            "It does not authorize an MMIO write, hardware silence, or a takeover.",
            "A long pause can leave official timers/work pending after restore; "
            "success here says nothing by itself about returning to normal use.",
        ]
    )
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("report", type=Path, help="copied R1WINDOW.BIN")
    parser.add_argument("--json", action="store_true", help="print observations as JSON")
    args = parser.parse_args(argv)

    try:
        report = parse_r1_window(args.report.read_bytes())
    except (OSError, R1WindowError) as exc:
        print(f"invalid R1 window report: {exc}", file=sys.stderr)
        return 2

    assessment = assess_r1_window(report)
    if args.json:
        print(json.dumps(assessment, indent=2, ensure_ascii=False))
    else:
        print(format_assessment(report, assessment))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
