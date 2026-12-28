#!/usr/bin/env python3
"""Decode and validate YILOG/YLCSGATE.BIN from lab2c_sdk_gate."""
import struct
import sys

FIELDS = (
    'magic', 'version', 'start_ms', 'elapsed_ms', 'task',
    'result', 'recovery', 'transport', 'first_diff', 'differences',
    'invalid_result', 'invalid_transport', 'invalid_events',
    'invalid_acquire_calls', 'invalid_read_calls', 'invalid_write_calls',
    'invalid_reference_ok', 'invalid_sector_zero',
    'alias_result', 'alias_events', 'alias_acquire_calls', 'alias_canary_ok',
    'acquire_calls', 'read_calls', 'write_calls',
    'evidence_events', 'evidence_dropped',
    'evidence_reference_ok', 'evidence_sector_zero', 'passed',
    'task_result', 'deleted', 'saved', 'checksum',
)
MAGIC = 0x32434753
PASS_MARK = 0x32534753
SD_INVALID = 1

EXPECTED = {
    'magic': MAGIC, 'version': 1,
    'result': 1, 'recovery': 0, 'transport': SD_INVALID,
    'first_diff': 512, 'differences': 0,
    'invalid_result': 0, 'invalid_transport': SD_INVALID,
    'invalid_events': 0, 'invalid_acquire_calls': 0,
    'invalid_read_calls': 0, 'invalid_write_calls': 0,
    'invalid_reference_ok': 1, 'invalid_sector_zero': 1,
    'alias_result': 0, 'alias_events': 0, 'alias_acquire_calls': 0,
    'alias_canary_ok': 1,
    'acquire_calls': 1, 'read_calls': 0, 'write_calls': 0,
    'evidence_events': 0, 'evidence_dropped': 0,
    'evidence_reference_ok': 1, 'evidence_sector_zero': 1,
    'passed': 0, 'task_result': PASS_MARK, 'deleted': 1, 'saved': 1,
}


def decode(data):
    if len(data) != len(FIELDS) * 4:
        raise ValueError(f'report is {len(data)} bytes, expected {len(FIELDS) * 4}')
    values = dict(zip(FIELDS, struct.unpack(f'<{len(FIELDS)}I', data)))
    mismatches = {k: values[k] for k, wanted in EXPECTED.items() if values[k] != wanted}
    if not 1 <= values['task'] <= 500:
        mismatches['task'] = values['task']
    if sum(values.values()) & 0xffffffff:
        mismatches['checksum_sum'] = sum(values.values()) & 0xffffffff
    return values, mismatches


def main(path):
    try:
        values, mismatches = decode(open(path, 'rb').read())
    except (OSError, ValueError) as exc:
        print(f'FAIL: {exc}')
        return 1
    for name in FIELDS:
        print(f'{name:24s} 0x{values[name]:08x}  {values[name]}')
    if mismatches:
        print('FAIL: ' + ', '.join(f'{k}=0x{v:08x}' for k, v in mismatches.items()))
        print('This is not a valid deny-path SDK gate report.')
        return 1
    print('PASS: deny-path SDK evidence gate; no card was read')
    return 0


if __name__ == '__main__':
    if len(sys.argv) != 2:
        print('usage: decode_lab2c_sdk_gate.py <YLCSGATE.BIN>')
        raise SystemExit(2)
    raise SystemExit(main(sys.argv[1]))
