#!/usr/bin/env python3
"""Independently check R1D timing evidence, without approving R1 or MMIO writes."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from decode_r1_timing import (
    ITERATION_LEVELS, ITERATION_PLAN, SAMPLE_CAPACITY, TICK_ADDR,
    R1TimingError, parse_r1_timing,
)

LOW_ENTRY = 0x015DA020
LOW_IMAGE_END = 0x015FF000  # exclusive validated loader payload envelope
LIMITATIONS = (
    "First versus repeat differences are observations only, not proof of cache effects.",
    "The software tick is not a reliable wall-clock; zero delta is not an execution failure.",
    "These measurements do not establish stable calibration or approve R1 or peripheral writes.",
)


def assess_r1_timing(report: dict[str, Any]) -> dict[str, Any]:
    errors: list[str] = []

    def check(condition: bool, message: str) -> None:
        if not condition:
            errors.append(message)

    entry = report["cpsr_at_entry"]
    flags = report["outcome_flags"]
    samples = report["samples"]
    entry_masked = bool(entry & 0xC0)

    def control_ok(cpsr: int) -> bool:
        return not (cpsr & 0xC0) and (cpsr & 0xFF) == (entry & 0xFF)

    check(report["sample_capacity"] == SAMPLE_CAPACITY, "sample_capacity must be 24")
    check(len(samples) == SAMPLE_CAPACITY, "sample array must contain 24 records")
    check(report["tick_addr"] == TICK_ADDR, "unexpected tick_addr")
    busy = report["busy_fn_addr"]
    check(LOW_ENTRY <= busy < LOW_IMAGE_END and busy % 4 == 0,
          "busy_fn_addr must be a word-aligned ARM function in the low-view payload")
    check(flags & ~3 == 0, "unknown outcome_flags bits")
    statuses = [s["status"] for s in samples]
    attempted = sum(status != 0 for status in statuses)
    completed = statuses.count(2)
    check(report["attempted_count"] == attempted, "attempted_count disagrees with samples")
    check(report["completed_count"] == completed, "completed_count disagrees with samples")
    check(0 <= report["completed_count"] <= report["attempted_count"] <= SAMPLE_CAPACITY,
          "counts outside capacity or completed exceeds attempted")
    # A final report has a DONE prefix, optionally one FAILED, then NOT_RUN.
    stopped = False
    failed_count = 0
    completed_deltas: list[int] = []
    for index, sample in enumerate(samples):
        label = f"stage {index + 1}"
        status = sample["status"]
        check(sample["stage_id"] == index + 1, f"{label}: stage_id mismatch")
        check(index < len(ITERATION_PLAN) and sample["iterations"] == ITERATION_PLAN[index],
              f"{label}: iteration plan mismatch")
        check(status in (0, 2, 3), f"{label}: invalid final status (running is incomplete)")
        if status == 0:
            stopped = True
            check(all(sample[k] == 0 for k in
                      ("tick_before", "tick_after", "cpsr_before", "cpsr_after")),
                  f"{label}: not_run contains measurements")
        else:
            check(not stopped, f"{label}: execution is not a contiguous prefix")
        before_ok = control_ok(sample["cpsr_before"])
        after_ok = control_ok(sample["cpsr_after"])
        if status == 2:
            check(before_ok and after_ok, f"{label}: done sample has changed or masked CPSR control")
            if before_ok and after_ok:
                completed_deltas.append((sample["tick_after"] - sample["tick_before"]) & 0xFFFFFFFF)
        elif status == 3:
            failed_count += 1
            check(not (before_ok and after_ok), f"{label}: failed without CPSR control violation")
            if not before_ok:
                check(all(sample[k] == 0 for k in ("tick_before", "tick_after", "cpsr_after")),
                      f"{label}: pre-loop CPSR failure must have no subsequent measurements")
            stopped = True
    check(failed_count <= 1, "more than one failed sample")
    if entry_masked:
        check(flags == 1, "masked entry requires exactly outcome flag 1")
        check(attempted == 0, "masked entry must leave all samples not_run")
    elif failed_count:
        check(flags == 2, "CPSR failure requires exactly outcome flag 2")
    else:
        check(flags == 0, "unmasked run without failed sample requires outcome_flags zero")
        check(completed == SAMPLE_CAPACITY, "unmasked run must complete all samples or record a failure")

    groups = []
    for index, iterations in enumerate(ITERATION_LEVELS):
        group = samples[index * 6:(index + 1) * 6]
        deltas = [
            ((s["tick_after"] - s["tick_before"]) & 0xFFFFFFFF)
            if s["status"] == 2 and control_ok(s["cpsr_before"]) and control_ok(s["cpsr_after"])
            else None for s in group
        ]
        first = deltas[0] if deltas else None
        repeats = deltas[1:]
        groups.append({
            "iterations": iterations,
            "first_delta_mod_2_32": first,
            "repeat_deltas_mod_2_32": repeats,
            "repeat_minus_first_ticks": [
                delta - first if delta is not None and first is not None else None
                for delta in repeats
            ],
        })
    observed = not errors and flags == 0 and any(completed_deltas)
    return {
        "build_id_hex": f"{report['build_id']:08x}",
        "report_consistent": not errors,
        "validation_errors": errors,
        "entry_i_f_masked": entry_masked,
        "attempted_count_observed": attempted,
        "completed_count_observed": completed,
        "outcome_flags": flags,
        "timing_observed": observed,
        "conclusion": "timing_observed" if observed else "requires_further_diagnosis",
        "iteration_groups": groups,
        "authorizes_r1": False,
        "authorizes_hardware_write": False,
        "limitations": list(LIMITATIONS),
    }


def format_assessment(report: dict[str, Any], assessment: dict[str, Any]) -> str:
    lines = ["BOOT-02 R1D independent timing observations",
             f"build_id: {assessment['build_id_hex']}",
             f"report_consistent: {assessment['report_consistent']}",
             f"conclusion: {assessment['conclusion']}"]
    lines.extend(f"  ERROR: {error}" for error in assessment["validation_errors"])
    for group in assessment["iteration_groups"]:
        lines.append(f"  iterations={group['iterations']} first={group['first_delta_mod_2_32']} "
                     f"repeat={group['repeat_deltas_mod_2_32']} "
                     f"repeat_minus_first={group['repeat_minus_first_ticks']}")
    lines.extend(assessment["limitations"])
    lines.extend(("authorizes_r1: False", "authorizes_hardware_write: False"))
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("report", type=Path, help="copied R1 timing report")
    parser.add_argument("--json", action="store_true", help="print independent observations as JSON")
    args = parser.parse_args(argv)
    try:
        report = parse_r1_timing(args.report.read_bytes())
    except (OSError, R1TimingError) as exc:
        print(f"invalid R1 timing report: {exc}", file=sys.stderr)
        return 2
    assessment = assess_r1_timing(report)
    print(json.dumps(assessment, indent=2) if args.json else format_assessment(report, assessment))
    return 0 if assessment["report_consistent"] else 2


if __name__ == "__main__":
    raise SystemExit(main())
