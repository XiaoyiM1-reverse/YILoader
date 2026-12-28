#!/usr/bin/env python3
"""Decode and validate YILOG/YLOWGATE.BIN from lab2c_owner_gate."""
import struct
import sys

FIELDS = (
    'magic', 'version', 'start_ms', 'elapsed_ms', 'task',
    'init_ok', 'init_state', 'init_reason',
    'init_attempts', 'init_refusals', 'init_restore_calls',
    'invalid_init', 'invalid_init_state',
    'overlap_result', 'overlap_recovery', 'overlap_transport',
    'overlap_state', 'overlap_attempts', 'overlap_refusals',
    'overlap_restore_calls', 'overlap_canary_ok',
    'invalid_args_result', 'invalid_args_recovery', 'invalid_args_transport',
    'invalid_args_events', 'invalid_args_attempts', 'invalid_args_refusals',
    'denied_result', 'denied_recovery', 'denied_transport',
    'denied_first_diff', 'denied_differences',
    'denied_events', 'denied_dropped', 'denied_reference_ok',
    'denied_sector_zero', 'denied_passed',
    'second_result', 'second_recovery', 'second_transport', 'second_events',
    'second_reference_ok', 'second_sector_zero', 'second_passed',
    'final_state', 'final_reason',
    'final_attempts', 'final_refusals', 'final_restore_calls',
    'task_result', 'deleted', 'saved', 'checksum',
)
MAGIC = 0x324f4759
PASS_MARK = 0x32504759
OWNER_BLOCKED = 1
OWNER_HANDOFF_UNPROVEN = 1
SD_INVALID = 1

EXPECTED = {
    'magic': MAGIC, 'version': 1,
    'init_ok': 1, 'init_state': OWNER_BLOCKED, 'init_reason': 0,
    'init_attempts': 0, 'init_refusals': 0, 'init_restore_calls': 0,
    'invalid_init': 0xffffffff, 'invalid_init_state': 0,
    'overlap_result': 0, 'overlap_recovery': 0, 'overlap_transport': SD_INVALID,
    'overlap_state': OWNER_BLOCKED, 'overlap_attempts': 0,
    'overlap_refusals': 0, 'overlap_restore_calls': 0x5a5a5a5a,
    'overlap_canary_ok': 1,
    'invalid_args_result': 0, 'invalid_args_recovery': 0,
    'invalid_args_transport': SD_INVALID, 'invalid_args_events': 0,
    'invalid_args_attempts': 0, 'invalid_args_refusals': 0,
    'denied_result': 1, 'denied_recovery': 0, 'denied_transport': SD_INVALID,
    'denied_first_diff': 512, 'denied_differences': 0,
    'denied_events': 0, 'denied_dropped': 0, 'denied_reference_ok': 1,
    'denied_sector_zero': 1, 'denied_passed': 0,
    'second_result': 1, 'second_recovery': 0, 'second_transport': SD_INVALID,
    'second_events': 0, 'second_reference_ok': 1,
    'second_sector_zero': 1, 'second_passed': 0,
    'final_state': OWNER_BLOCKED, 'final_reason': OWNER_HANDOFF_UNPROVEN,
    'final_attempts': 2, 'final_refusals': 2, 'final_restore_calls': 0,
    'task_result': PASS_MARK, 'deleted': 1, 'saved': 1,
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
        print('This is not a valid SDK-owned deny-gate report.')
        return 1
    print('PASS: SDK-owned denial gate; no card was read')
    return 0


if __name__ == '__main__':
    if len(sys.argv) != 2:
        print('usage: decode_lab2c_owner_gate.py <YLOWGATE.BIN>')
        raise SystemExit(2)
    raise SystemExit(main(sys.argv[1]))
