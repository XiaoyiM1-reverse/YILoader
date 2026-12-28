"""Decode a 128-byte RAM dump or a single LC1: UART report line."""
import argparse
import json
import re
import struct
from pathlib import Path


def decode(raw):
    if len(raw) != 128:
        raise ValueError('expected 128 bytes')
    w = struct.unpack('<32I', raw)
    if w[:2] != (0x3143424c, 1) or w[30] != 0x454e4f44:
        raise ValueError('missing or incomplete LabC1 v1 report')
    if sum(w) & 0xffffffff:
        raise ValueError('invalid LabC1 checksum')
    if w[16] not in (0, 1) or w[17] not in (0, 1) or any(w[18:30]):
        raise ValueError('invalid flags or reserved words')
    return dict(image_bytes=w[3], entry_cpsr=hex(w[2]), caller_sp=hex(w[4]),
                stack_top=hex(w[5]), restored_sp=hex(w[6]), main_sp=hex(w[7]),
                main_cpsr=hex(w[8]), bss_or=hex(w[9]), init=[hex(i) for i in w[10:12]],
                stack_bottom=hex(w[12]), main_return=hex(w[13]), final_cpsr=hex(w[14]),
                canary=hex(w[15]), passed=bool(w[16]), mode=('ram', 'uart3')[w[17]])


def from_uart(line):
    if not re.fullmatch(rb'LC1:[0-9a-fA-F]{256}\r?\n?', line):
        raise ValueError('expected one complete LC1 UART line')
    return bytes.fromhex(line[4:].decode('ascii'))


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('input', type=Path)
    p.add_argument('--uart', action='store_true')
    a = p.parse_args()
    try:
        raw = a.input.read_bytes()
        print(json.dumps(decode(from_uart(raw) if a.uart else raw), indent=2))
    except (OSError, ValueError) as e:
        p.exit(1, f'{e}\n')
