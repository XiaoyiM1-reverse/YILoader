"""Decode B6.8 passive observations. No ownership inference."""
import argparse
import json
import struct
from collections import Counter
from pathlib import Path

if __package__:
    from .decode_b5 import STATUS, frame
else:
    from decode_b5 import STATUS, frame


def decode(data):
    if len(data) != 6564:
        raise ValueError('expected 6564 bytes')
    w = struct.unpack('<1641I', data)
    magic, version, cpsr, status, rounds, count, task, deleted = w[:8]
    if (magic != 0x38364259 or version != 1 or sum(w) & 0xffffffff or
            status >= len(STATUS) or status == 7 or rounds > 4 or count > 96 or
            task > 500 or deleted > 1 or w[8] or w[24] or
            any(w[40+count*16:1576]) or any(w[1576+rounds*16:-1]) or
            any(w[1576+i*16] != i+1 for i in range(rounds)) or
            (not status and (rounds != 4 or not task or not deleted))):
        raise ValueError('invalid B68 report')

    def unpack(i):
        words = w[i:i+16]
        result = frame(words[:9])
        names = ('request','ack','pins','status','enable','signal','dma_end')
        result['raw'].update({k:f'{v:08X}' for k,v in zip(names, words[9:])})
        if 0xffffffff in words[9:]:
            return dict(kind='suspect', phase=words[0], raw=result['raw'])
        result.update(gate_bits=(words[9] >> 16) & 3, ack_bit=words[10] & 1,
                      group7=words[11] & 31, dma_changed=words[3] != words[15])
        return result

    samples = [unpack(40+i*16) for i in range(count)]
    counts = Counter(s['kind'] if s['phase'] else 'phase_changed' for s in samples)
    outcome = ('experiment_failed' if status else 'window_nonzero' if counts['window_nonzero']
               else 'window_zero' if counts['window_zero'] else 'not_captured')
    return dict(cpsr=f'{cpsr:08X}', status=STATUS[status], rounds=rounds, task=task,
                deleted=deleted, counts=dict(counts), outcome=outcome, before=unpack(8),
                samples=samples, returned=[unpack(1576+i*16) for i in range(rounds)],
                after=unpack(24))


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('report',type=Path)
    args = parser.parse_args()
    try:
        print(json.dumps(decode(args.report.read_bytes()),indent=2))
    except (ValueError,OSError) as e:
        parser.error(str(e))
