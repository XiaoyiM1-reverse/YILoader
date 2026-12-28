#!/usr/bin/env python3
"""Host-side checks for the on-target journal/recovery report decoder."""
import struct
import unittest
import zlib

import decode_lab2c_journal_probe as d


def make_record(sequence, run_id, stage, flags, failure_stage=0,
                failure_reason=0, detail=None):
    detail = detail or [0] * 7
    words = [
        d.JOURNAL_MAGIC, 1, sequence, run_id, stage, flags,
        failure_stage, failure_reason, *detail,
    ]
    crc = zlib.crc32(struct.pack("<15I", *words)) & 0xFFFFFFFF
    return struct.pack("<16I", *words, crc or 1)


def make_journals():
    first = bytearray(2048)
    first[0:64] = make_record(0, d.RUN_FIRST, 1, 1)
    first[64:128] = make_record(
        1, d.RUN_FIRST, 2, 0, d.FAIL_STAGE_SENTINEL,
        d.FAIL_REASON_SENTINEL, [0x1100 + i for i in range(7)],
    )
    first[128:192] = make_record(2, d.RUN_FIRST, 7, 2)
    first[192:256] = make_record(3, d.RUN_FIRST, 9, 6)
    second = bytearray(2048)
    second[0:64] = make_record(0, d.RUN_SECOND, 1, 1)
    second[64:128] = make_record(
        1, d.RUN_SECOND, 2, 0, d.FAIL_STAGE_SENTINEL,
        d.FAIL_REASON_SENTINEL, [0x1100 + i for i in range(7)],
    )
    second[128:192] = make_record(2, d.RUN_SECOND, 7, 2)
    # Simulated partial next write: one non-zero checksum word only.
    struct.pack_into("<I", second, 3 * 64 + 15 * 4, 1)
    return bytes(first), bytes(second)


def make_report(**changes):
    values = {name: 0 for name in d.PRE_FIELDS}
    values.update(d.EXPECTED)
    values.update(start_ms=1000, elapsed_ms=123, task=7)
    values.update(changes)
    first, second = make_journals()
    words = struct.pack(
        f"<{len(d.PRE_FIELDS)}I", *(values[name] for name in d.PRE_FIELDS)
    ) + first + second
    checksum = (-sum(struct.unpack(f"<{d.TOTAL_WORDS - 1}I", words))) & 0xFFFFFFFF
    return words + struct.pack("<I", checksum)


class JournalProbeDecoderTests(unittest.TestCase):
    def test_decoder_shape_matches_c_report(self):
        self.assertEqual(d.TOTAL_WORDS, 1101)
        self.assertEqual(set(d.EXPECTED), set(d.PRE_FIELDS) - {
            "start_ms", "elapsed_ms", "task",
        })

    def test_valid_ram_only_report_and_journals(self):
        values, bad = d.decode(make_report())
        self.assertFalse(bad)
        self.assertEqual(values["task_result"], d.PASS_MARK)
        self.assertEqual(values["first_journal"]["count"], 4)
        self.assertEqual(values["first_journal"]["tail"], 0)
        self.assertEqual(values["second_journal"]["count"], 3)
        self.assertEqual(values["second_journal"]["tail"], 1)
        self.assertEqual(
            [r["stage"] for r in values["first_journal"]["records"]],
            [1, 2, 7, 9],
        )
        self.assertEqual(
            [r["flags"] for r in values["first_journal"]["records"]],
            [1, 0, 2, 6],
        )

    def test_claims_that_would_overstate_recovery_are_rejected(self):
        _, bad = d.decode(make_report(
            truncated_tail=0,
            truncated_mark_result=0,
            repeat_mark_identical=0,
            first_collected_can_start=0,
            checks_passed=0,
        ))
        self.assertTrue({
            "truncated_tail", "truncated_mark_result",
            "repeat_mark_identical", "first_collected_can_start",
            "checks_passed",
        } <= bad.keys())

    def test_crc_damage_shortens_prefix_and_keeps_unfinished_evidence(self):
        data = bytearray(make_report())
        first_at = len(d.PRE_FIELDS) * 4
        data[first_at + 64] ^= 1  # corrupt one committed byte of record 1
        _, bad = d.decode(bytes(data))
        self.assertIn("first_journal_prefix", bad)
        self.assertIn("first_journal_records", bad)
        self.assertEqual(bad["first_journal_prefix"][0], 1)
        self.assertEqual(bad["first_journal_prefix"][2], 1)

    def test_partial_tail_must_be_nonzero_only_after_valid_prefix(self):
        data = bytearray(make_report())
        second_at = len(d.PRE_FIELDS) * 4 + 2048
        data[second_at + 3 * 64 + 15 * 4] = 0
        _, bad = d.decode(bytes(data))
        self.assertIn("second_journal_prefix", bad)
        self.assertIn("second_partial_tail_words", bad)

    def test_checksum_and_length(self):
        data = bytearray(make_report())
        data[0] ^= 1
        _, bad = d.decode(bytes(data))
        self.assertIn("magic", bad)
        self.assertIn("checksum_sum", bad)
        with self.assertRaises(ValueError):
            d.decode(b"123")


if __name__ == "__main__":
    unittest.main()
