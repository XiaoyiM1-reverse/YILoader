#!/usr/bin/env python3
"""Host-side checks for the SDK evidence-gate report decoder."""
import struct
import unittest

import decode_lab2c_sdk_gate as d


def record(**changes):
    values = {name: 0 for name in d.FIELDS}
    values.update(d.EXPECTED)
    values.update(task=7, start_ms=1000, elapsed_ms=100)
    values.update(changes)
    values['checksum'] = (-sum(values.values())) & 0xffffffff
    return struct.pack(f'<{len(d.FIELDS)}I', *(values[k] for k in d.FIELDS))


class DecoderTests(unittest.TestCase):
    def test_expected_deny_path_record(self):
        values, bad = d.decode(record())
        self.assertEqual(values['result'], 1)
        self.assertFalse(bad)

    def test_no_false_pass_marker(self):
        _, bad = d.decode(record(result=5, recovery=1, passed=1, evidence_events=33))
        self.assertTrue({'result', 'recovery', 'passed', 'evidence_events'} <= bad.keys())

    def test_invalid_range_cannot_touch_bus(self):
        _, bad = d.decode(record(invalid_acquire_calls=1, invalid_events=3))
        self.assertIn('invalid_acquire_calls', bad)
        self.assertIn('invalid_events', bad)

    def test_alias_guard_detected(self):
        _, bad = d.decode(record(alias_result=1, alias_canary_ok=0))
        self.assertEqual(set(bad), {'alias_result', 'alias_canary_ok'})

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
