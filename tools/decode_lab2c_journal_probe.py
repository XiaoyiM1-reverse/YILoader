#!/usr/bin/env python3
"""Decode YILOG/YLLC2J.BIN from the on-target journal/recovery probe.

This validates only the RAM-only SDK probe.  It is not a Lab2-C card-read or
M1 ownership-backend result.
"""
import struct
import sys
import zlib

MAGIC = 0x324A434C
PASS_MARK = 0x53504A4C
RUN_FIRST = 0x11A2B3C4
RUN_SECOND = 0x55667788
FAIL_STAGE_SENTINEL = 3
FAIL_REASON_SENTINEL = 0x51A7E001
FAIL_DETAIL0_SENTINEL = 0x1100

# 76 scalar words, then first_journal[512], second_journal[512], checksum.
PRE_FIELDS = (
    "magic", "version", "start_ms", "elapsed_ms", "task",
    "initial_status", "initial_count", "initial_tail", "initial_can_start",
    "begin_first",
    "first_armed_status", "first_armed_count", "first_armed_run_id",
    "first_armed_can_start",
    "first_progress_result", "first_finish_result",
    "first_finished_status", "first_finished_count", "first_finished_tail",
    "first_finished_run_id", "first_finished_can_start",
    "first_finished_failure_stage", "first_finished_failure_reason",
    "first_finished_failure_detail0",
    "blocked_begin_result", "blocked_begin_identical",
    "blocked_begin_status", "blocked_begin_count",
    "first_mark_result",
    "first_collected_status", "first_collected_count", "first_collected_tail",
    "first_collected_run_id", "first_collected_can_start",
    "first_collected_last_stage", "first_collected_last_flags",
    "first_collected_failure_stage", "first_collected_failure_reason",
    "first_collected_failure_detail0",
    "repeat_mark_result", "repeat_mark_identical", "repeat_mark_count",
    "begin_second_result",
    "second_armed_status", "second_armed_count", "second_armed_run_id",
    "second_armed_can_start",
    "second_progress_result", "second_finish_result",
    "second_finished_status", "second_finished_count", "second_finished_tail",
    "second_finished_can_start",
    "truncated_status", "truncated_count", "truncated_tail",
    "truncated_run_id", "truncated_can_start",
    "truncated_last_stage", "truncated_last_flags",
    "truncated_failure_stage", "truncated_failure_detail0",
    "truncated_mark_result", "truncated_mark_identical",
    "truncated_mark_status", "truncated_mark_count",
    "blocked_after_trunc_result", "blocked_after_trunc_identical",
    "blocked_after_trunc_status", "blocked_after_trunc_count",
    "null_inspect_result", "null_can_start",
    "checks_passed", "task_result", "deleted", "saved",
)
JOURNAL_WORDS = 512
TOTAL_WORDS = len(PRE_FIELDS) + 2 * JOURNAL_WORDS + 1
TOTAL_BYTES = TOTAL_WORDS * 4

EXPECTED = {
    "magic": MAGIC, "version": 1,
    "initial_status": 0, "initial_count": 0, "initial_tail": 0,
    "initial_can_start": 1, "begin_first": 0,
    "first_armed_status": 1, "first_armed_count": 1,
    "first_armed_run_id": RUN_FIRST, "first_armed_can_start": 0,
    "first_progress_result": 0, "first_finish_result": 0,
    "first_finished_status": 2, "first_finished_count": 3,
    "first_finished_tail": 0, "first_finished_run_id": RUN_FIRST,
    "first_finished_can_start": 0,
    "first_finished_failure_stage": FAIL_STAGE_SENTINEL,
    "first_finished_failure_reason": FAIL_REASON_SENTINEL,
    "first_finished_failure_detail0": FAIL_DETAIL0_SENTINEL,
    "blocked_begin_result": 1, "blocked_begin_identical": 1,
    "blocked_begin_status": 2, "blocked_begin_count": 3,
    "first_mark_result": 0,
    "first_collected_status": 3, "first_collected_count": 4,
    "first_collected_tail": 0, "first_collected_run_id": RUN_FIRST,
    "first_collected_can_start": 1,
    "first_collected_last_stage": 9, "first_collected_last_flags": 6,
    "first_collected_failure_stage": FAIL_STAGE_SENTINEL,
    "first_collected_failure_reason": FAIL_REASON_SENTINEL,
    "first_collected_failure_detail0": FAIL_DETAIL0_SENTINEL,
    "repeat_mark_result": 4, "repeat_mark_identical": 1,
    "repeat_mark_count": 4, "begin_second_result": 0,
    "second_armed_status": 1, "second_armed_count": 1,
    "second_armed_run_id": RUN_SECOND, "second_armed_can_start": 0,
    "second_progress_result": 0, "second_finish_result": 0,
    "second_finished_status": 2, "second_finished_count": 3,
    "second_finished_tail": 0, "second_finished_can_start": 0,
    "truncated_status": 2, "truncated_count": 3, "truncated_tail": 1,
    "truncated_run_id": RUN_SECOND, "truncated_can_start": 0,
    "truncated_last_stage": 7, "truncated_last_flags": 2,
    "truncated_failure_stage": FAIL_STAGE_SENTINEL,
    "truncated_failure_detail0": FAIL_DETAIL0_SENTINEL,
    "truncated_mark_result": 2, "truncated_mark_identical": 1,
    "truncated_mark_status": 2, "truncated_mark_count": 3,
    "blocked_after_trunc_result": 1,
    "blocked_after_trunc_identical": 1,
    "blocked_after_trunc_status": 2, "blocked_after_trunc_count": 3,
    "null_inspect_result": 6, "null_can_start": 0,
    "checks_passed": 1, "task_result": PASS_MARK,
    "deleted": 1, "saved": 1,
}

RECORD_FIELDS = (
    "magic", "version", "sequence", "run_id", "stage", "flags",
    "failure_stage", "failure_reason", "detail", "checksum",
)
JOURNAL_MAGIC = 0x4A32434C


def parse_journal(raw):
    """Validate CRC-32 records and return the committed prefix plus tail."""
    if len(raw) != JOURNAL_WORDS * 4:
        raise ValueError(f"journal is {len(raw)} bytes, expected {JOURNAL_WORDS * 4}")
    words = struct.unpack(f"<{JOURNAL_WORDS}I", raw)
    records = []
    run_id = 0
    count = 0
    for index in range(32):
        off = index * 16
        slot = words[off:off + 16]
        if not any(slot):
            break
        magic, version, sequence, rec_run = slot[:4]
        if magic != JOURNAL_MAGIC or version != 1 or slot[15] == 0:
            break
        crc = zlib.crc32(raw[off * 4:off * 4 + 60]) & 0xFFFFFFFF
        expected_crc = crc or 1
        if slot[15] != expected_crc:
            break
        if sequence != count or (count and rec_run != run_id):
            break
        if count == 0:
            run_id = rec_run
        records.append({
            "sequence": sequence, "run_id": rec_run, "stage": slot[4],
            "flags": slot[5], "failure_stage": slot[6],
            "failure_reason": slot[7], "detail": list(slot[8:15]),
            "checksum": slot[15],
        })
        count += 1
    if count == 32:
        tail = 2
    elif all(word == 0 for word in words[count * 16:(count + 1) * 16]):
        tail = 0
    else:
        tail = 1
    return {
        "count": count, "run_id": run_id if count else 0, "tail": tail,
        "records": records, "words": words,
    }


def _check_journals(values):
    errors = {}
    first = parse_journal(values["first_journal"])
    second = parse_journal(values["second_journal"])
    values["first_journal"] = first
    values["second_journal"] = second
    if (first["count"], first["run_id"], first["tail"]) != (4, RUN_FIRST, 0):
        errors["first_journal_prefix"] = (
            first["count"], first["run_id"], first["tail"]
        )
    if (second["count"], second["run_id"], second["tail"]) != (3, RUN_SECOND, 1):
        errors["second_journal_prefix"] = (
            second["count"], second["run_id"], second["tail"]
        )
    first_shapes = [
        (r["stage"], r["flags"], r["failure_stage"], r["failure_reason"])
        for r in first["records"]
    ]
    second_shapes = [
        (r["stage"], r["flags"], r["failure_stage"], r["failure_reason"])
        for r in second["records"]
    ]
    wanted_first = [
        (1, 1, 0, 0), (2, 0, FAIL_STAGE_SENTINEL, FAIL_REASON_SENTINEL),
        (7, 2, 0, 0), (9, 6, 0, 0),
    ]
    wanted_second = [
        (1, 1, 0, 0), (2, 0, FAIL_STAGE_SENTINEL, FAIL_REASON_SENTINEL),
        (7, 2, 0, 0),
    ]
    if first_shapes != wanted_first:
        errors["first_journal_records"] = first_shapes
    if second_shapes != wanted_second:
        errors["second_journal_records"] = second_shapes
    if len(first["records"]) > 1 and first["records"][1]["detail"] != [
        0x1100 + i for i in range(7)
    ]:
        errors["first_failure_detail"] = first["records"][1]["detail"]
    if len(second["records"]) > 1 and second["records"][1]["detail"] != [
        0x1100 + i for i in range(7)
    ]:
        errors["second_failure_detail"] = second["records"][1]["detail"]
    # The copied second journal is read back after the invalid tail word was
    # added.  Everything after that word must remain zero at the snapshot.
    tail_slot = second["words"][3 * 16:4 * 16]
    if tail_slot != (0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 1):
        errors["second_partial_tail_words"] = tail_slot
    return errors


def decode(data):
    if len(data) != TOTAL_BYTES:
        raise ValueError(f"report is {len(data)} bytes, expected {TOTAL_BYTES}")
    words = struct.unpack(f"<{TOTAL_WORDS}I", data)
    values = dict(zip(PRE_FIELDS, words[:len(PRE_FIELDS)]))
    first_at = len(PRE_FIELDS) * 4
    second_at = first_at + JOURNAL_WORDS * 4
    values["first_journal"] = data[first_at:second_at]
    values["second_journal"] = data[second_at:second_at + JOURNAL_WORDS * 4]
    values["checksum"] = words[-1]
    mismatches = {
        key: values[key]
        for key, wanted in EXPECTED.items()
        if values[key] != wanted
    }
    if not 1 <= values["task"] <= 500:
        mismatches["task"] = values["task"]
    if sum(words) & 0xFFFFFFFF:
        mismatches["checksum_sum"] = sum(words) & 0xFFFFFFFF
    mismatches.update(_check_journals(values))
    return values, mismatches


def main(path):
    try:
        values, mismatches = decode(open(path, "rb").read())
    except (OSError, ValueError) as exc:
        print(f"FAIL: {exc}")
        return 1
    for name in PRE_FIELDS:
        print(f"{name:36s} 0x{values[name]:08x}  {values[name]}")
    if mismatches:
        for name, value in mismatches.items():
            print(f"FAIL: {name}={value!r}")
        print("This is not a valid on-target journal/recovery probe report.")
        return 1
    print("PASS: RAM-only SDK journal/recovery probe; no SDHCI/card access proven")
    print(
        "first: count=%d run=0x%08x tail=%d; second: count=%d run=0x%08x tail=%d"
        % (
            values["first_journal"]["count"], values["first_journal"]["run_id"],
            values["first_journal"]["tail"], values["second_journal"]["count"],
            values["second_journal"]["run_id"], values["second_journal"]["tail"],
        )
    )
    return 0


if __name__ == "__main__":
    if len(sys.argv) != 2:
        print("usage: decode_lab2c_journal_probe.py <YLLC2J.BIN>")
        raise SystemExit(2)
    raise SystemExit(main(sys.argv[1]))
