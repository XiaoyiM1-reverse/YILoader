#!/usr/bin/env python3
"""Summarize a BOOT-02 R0 report for the next human review.

This script derives only the observations justified by the R0 raw fields. It
does not choose a boot image, approve a hardware write, or prove that any
engine is idle. In particular, zero busy/pending/status bits never make the
official buffers safe to reuse.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from decode_snapshot import MMIO_LABELS, SnapshotError, parse_snapshot

CPSR_MODE_NAMES = {
    0x10: "User",
    0x11: "FIQ",
    0x12: "IRQ",
    0x13: "Supervisor",
    0x17: "Abort",
    0x1B: "Undefined",
    0x1F: "System",
}
F2_STATE_NAMES = {0: "OFF", 1: "REC", 2: "FROZEN", 3: "DONE"}
EXPECTED_MMIO = frozenset(MMIO_LABELS)


def assess_snapshot(snapshot: dict[str, Any]) -> dict[str, Any]:
    """Turn already validated raw values into small, explicit observations."""
    cpsr = snapshot["cpsr_at_entry"]
    mode = cpsr & 0x1F
    values = {word["address"]: word["value"] for word in snapshot["mmio"]}
    missing = sorted(EXPECTED_MMIO - values.keys())
    unexpected = sorted(values.keys() - EXPECTED_MMIO)

    audio_data = values.get(0x30150040)
    audio_control = values.get(0x301500C0)
    display_status = values.get(0x301903F0)
    sdhci_present = values.get(0x21A00024)

    return {
        "cpsr_mode": CPSR_MODE_NAMES.get(mode, "unknown"),
        "cpsr_mode_known": mode in CPSR_MODE_NAMES,
        "cpsr_irq_masked": bool(cpsr & (1 << 7)),
        "cpsr_fiq_masked": bool(cpsr & (1 << 6)),
        "cpsr_thumb_bit": bool(cpsr & (1 << 5)),
        "tick_changed": snapshot["tick_second"] != snapshot["tick_first"],
        "tick_delta_mod_2_32": (
            snapshot["tick_second"] - snapshot["tick_first"]
        )
        & 0xFFFFFFFF,
        "f2_state_name": F2_STATE_NAMES.get(snapshot["f2_state"], "unknown"),
        "f2_state_is_rec": snapshot["f2_state"] == 1,
        "f2_plus_is_one": snapshot["f2_plus"] == 1,
        "f2_busy_nonzero": snapshot["f2_busy"] != 0,
        "pending_nonzero": bool(
            snapshot["pending_old_way"] or snapshot["pending_new_way"]
        ),
        # This is the R2 "already idle, skip write" test, not an idleness proof.
        "audio_r2_skip_formula_met": (
            audio_data == 0
            and audio_control is not None
            and (audio_control & 1) == 0
        ),
        "display_plane0_bit": (
            None if display_status is None else bool(display_status & 1)
        ),
        "sdhci_inhibit_bits": (
            None if sdhci_present is None else sdhci_present & 7
        ),
        "missing_mmio": missing,
        "unexpected_mmio": unexpected,
    }


def format_assessment(
    snapshot: dict[str, Any], assessment: dict[str, Any]
) -> str:
    lines = [
        "BOOT-02 R0 observations (report verified; NOT an automatic go/no-go)",
        (
            f"CPSR: mode={assessment['cpsr_mode']} "
            f"(known={assessment['cpsr_mode_known']}), "
            f"I={int(assessment['cpsr_irq_masked'])}, "
            f"F={int(assessment['cpsr_fiq_masked'])}, "
            f"T-bit={int(assessment['cpsr_thumb_bit'])}"
        ),
        (
            f"tick: {snapshot['tick_first']} -> {snapshot['tick_second']} "
            f"(changed={assessment['tick_changed']}, "
            f"delta mod 2^32={assessment['tick_delta_mod_2_32']}, "
            f"spin={snapshot['tick_spin']})"
        ),
        (
            f"f2: state={assessment['f2_state_name']} "
            f"({snapshot['f2_state']}), plus={snapshot['f2_plus']}, "
            f"busy={snapshot['f2_busy']}, "
            f"pending_old={snapshot['pending_old_way']}, "
            f"pending_new={snapshot['pending_new_way']}"
        ),
        (
            "f2 entry-window indicators: "
            f"state==REC: {assessment['f2_state_is_rec']}; "
            f"plus==1: {assessment['f2_plus_is_one']}; "
            f"busy!=0: {assessment['f2_busy_nonzero']}; "
            f"pending!=0: {assessment['pending_nonzero']}"
        ),
        "  A matching state/plus does not prove that live_task or DMA is idle.",
        (
            "audio R2 skip formula (DMA data==0 and control bit0==0): "
            f"{assessment['audio_r2_skip_formula_met']}"
        ),
        "  True only means the documented R2 trial would skip its write; "
        "it is not proof that all audio work has stopped.",
        (
            "display: plane0 bit (0x301903F0 bit0)="
            f"{assessment['display_plane0_bit']}"
        ),
        (
            "SDHCI: Present State inhibit bits "
            f"(0x21A00024 bits 2:0)={assessment['sdhci_inhibit_bits']}"
        ),
    ]
    if assessment["missing_mmio"] or assessment["unexpected_mmio"]:
        lines.append(
            "MMIO set differs from the R0 v1 layout: "
            f"missing={[hex(x) for x in assessment['missing_mmio']]}, "
            f"unexpected={[hex(x) for x in assessment['unexpected_mmio']]}"
        )
    else:
        lines.append("MMIO set: matches the 15-address R0 v1 layout")
    lines.extend(
        [
            "",
            "This summary does not authorize R1-R5 or any MMIO write.",
            "Read the raw report, compare it with all three BOOT-02 reports, "
            "and record the deviations before designing the next experiment.",
        ]
    )
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("snapshot", type=Path, help="copied R0SNAP.BIN")
    parser.add_argument(
        "--json", action="store_true", help="print observations as JSON"
    )
    args = parser.parse_args(argv)

    try:
        snapshot = parse_snapshot(args.snapshot.read_bytes())
    except (OSError, SnapshotError) as exc:
        print(f"invalid snapshot: {exc}", file=sys.stderr)
        return 2

    assessment = assess_snapshot(snapshot)
    if args.json:
        print(json.dumps(assessment, indent=2, ensure_ascii=False))
    else:
        print(format_assessment(snapshot, assessment))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
