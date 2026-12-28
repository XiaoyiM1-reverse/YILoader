"""Decode the Lab2-C entry marker or warm-reboot diagnostic slots."""
import argparse
import hashlib
from pathlib import Path
import struct

STAGES = ('', 'ARM', 'WORKER', 'HANDOFF', 'PREPARE', 'OPEN', 'MBR',
          'REFERENCE', 'ZERO_CHECK', 'WRITE', 'READBACK', 'FINISH', 'TONE_RETURNED', 'WAIT_IDLE')
HANDOFF = ('', 'FREEZE', 'DRAIN_SAMPLE', 'ISOLATE_SAMPLE', 'CONFIGURE')


def decode(raw, tag):
    if len(raw) not in (28, 56):
        raise ValueError(f'INVALID_RECORD_SIZE={len(raw)}')
    records = []
    for words in struct.iter_unpack('<7I', raw):
        magic, bound_tag, seq, stage, index, result, _ = words
        if (magic == 0x3144474c and bound_tag == tag and 0 < seq < 1024 and
                0 < stage < len(STAGES) and sum(words) & 0xffffffff == 0):
            name = STAGES[stage]
            if name == 'HANDOFF' and 0 < index < len(HANDOFF):
                name += '/' + HANDOFF[index]
            records.append((seq, name, index, 'ENTER' if result == 0xffffffff else f'0x{result:x}'))
    if not records:
        raise ValueError('NO_VALID_DIAGNOSTIC_RECORD')
    return sorted(records)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('record', type=Path)
    parser.add_argument('--payload', type=Path, default=Path(__file__).with_name('MIDPOINT-11-SECTORS.bin'))
    args = parser.parse_args()
    try:
        payload = args.payload.read_bytes()
        if len(payload) != 5632 or not payload.startswith(b'Lab2C midpoint v1\0'):
            raise ValueError('INVALID_PAYLOAD')
        tag = int.from_bytes(hashlib.sha256(b'G-RAW-DIAG-1'+payload[:512]).digest()[:4], 'little')
        for seq, stage, index, result in decode(args.record.read_bytes(), tag):
            print(f'SEQ={seq} STAGE={stage} INDEX={index} RESULT={result}')
    except (OSError, ValueError) as exc:
        parser.exit(1, f'{exc}\n')


if __name__ == '__main__':
    main()
