#!/usr/bin/env python3
"""Host-side checks for the SDK-owned admission-gate report decoder."""
import struct
import unittest

import decode_lab2c_owner_gate as d


def record(**changes):
    values = {name: 0 for name in d.FIELDS}
    values.update(d.EXPECTED)
    values.update(task=7, start_ms=1000, elapsed_ms=100)
    values.update(changes)
    values['checksum'] = (-sum(values.values())) & 0xffffffff
    return struct.pack(f'<{len(d.FIELDS)}I', *(values[k] for k in d.FIELDS))


class DecoderTests(unittest.TestCase):
    def test_expected_owner_deny_record(self):
        values, bad = d.decode(record())
        self.assertEqual(values['final_state'], d.OWNER_BLOCKED)
        self.assertEqual(values['final_attempts'], 2)
        self.assertEqual(values['final_refusals'], 2)
        self.assertFalse(bad)

    def test_no_false_pass_marker(self):
        _, bad = d.decode(record(denied_result=5, denied_recovery=1,
                                 denied_passed=1, denied_events=33))
        self.assertTrue({'denied_result', 'denied_recovery',
                         'denied_passed', 'denied_events'} <= bad.keys())

    def test_invalid_init_must_stay_invalid(self):
        _, bad = d.decode(record(invalid_init_state=1))
        self.assertEqual(set(bad), {'invalid_init_state'})

    def test_overlap_must_leave_owner_untouched(self):
        _, bad = d.decode(record(overlap_attempts=1, overlap_canary_ok=0))
        self.assertTrue({'overlap_attempts', 'overlap_canary_ok'} <= bad.keys())

    def test_refusal_must_not_arm_second_call(self):
        _, bad = d.decode(record(final_attempts=1, final_refusals=1))
        self.assertEqual(set(bad), {'final_attempts', 'final_refusals'})

    def test_checksum_and_length(self):
        data = bytearray(record())
        data[0] ^= 1
        _, bad = d.decode(bytes(data))
        self.assertIn('magic', bad)
        self.assertIn('checksum_sum', bad)
        with self.assertRaises(ValueError):
            d.decode(b'123')


if __name__ == '__main__':
    unittest.main()
