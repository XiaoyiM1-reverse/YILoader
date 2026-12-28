"""Decode YB69 v1. Counts describe polls, not commands or bytes transferred."""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import struct


HEADER = ('magic version cpsr task deleted status start_ms elapsed_ms polls count '
          'dropped max_gap_ms read_polls write_polls complete_polls wait_save_ms').split()
FIELDS = ('ms first dma present host clock status enable signal dma_end last '
          'pending_new pending_old live shot').split()
CAPACITY = 1080
WORDS = len(HEADER) + len(FIELDS) * CAPACITY + 1
MASK = 0xFFFFFFFF


def decode(data):
    if len(data) != WORDS * 4:
        raise ValueError('expected 64868 bytes')
    words = struct.unpack(f'<{WORDS}I', data)
    result = dict(zip(HEADER, words))
    if data[:4] != b'YB69' or result['version'] != 1:
        raise ValueError('unsupported magic/version')
    if sum(words) & MASK:
        raise ValueError('checksum mismatch')
    result['magic'] = 'YB69'
    count = result['count']
    if count > CAPACITY or count > result['polls'] or result['deleted'] > 1:
        raise ValueError('invalid count or deletion flag')
    end = len(HEADER) + count * len(FIELDS)
    if any(words[end:-1]):
        raise ValueError('nonzero unused slots')
    frames, shots = [], set()
    per_second = Counter()
    retained = dict.fromkeys(('read', 'write', 'complete'), 0)
    for off in range(len(HEADER), end, len(FIELDS)):
        f = dict(zip(FIELDS, words[off:off + len(FIELDS)]))
        ms = f['ms']
        per_second[ms // 1000] += 1
        # Status 1 includes a regressed final NOW(); keep earlier valid frames.
        if (ms >= 60000 or (ms > result['elapsed_ms'] and result['status'] != 1)
                or per_second[ms // 1000] > 18
                or (frames and ms < frames[-1]['ms'])):
            raise ValueError('invalid frame timestamp or per-second quota')
        f['lv_on'] = f['live'] & 255
        f['freeze'] = (f['live'] >> 8) & 255
        relative = (f['shot'] - result['start_ms']) & MASK
        f['shot_ms'] = None
        if f['shot'] and relative < min(60000, max(ms, result['elapsed_ms']) + 1):
            shots.add(relative)
            f['shot_ms'] = relative
        f['window'] = bool(f['first'] == f['last'] and f['first'] & 1
                           and (f['host'] or f['clock']))
        for name, field, bit in (('read', 'present', 9), ('write', 'present', 8),
                                 ('complete', 'status', 1)):
            f[name] = f['window'] and bool(f[field] & (1 << bit))
            retained[name] += f[name]
        frames.append(f)
    for name, hits in retained.items():
        if not hits <= result[name + '_polls'] <= result['polls']:
            raise ValueError(f'inconsistent {name} poll count')
    result.update(frames=frames, shot_anchors_ms=sorted(shots), retained_hits=retained,
                  note='Poll hits and retained frames are not transfers. Shot anchors do not identify files.')
    return result


def _live_index(data):
    # f2 live_close: all offsets relative to the end of the original JPEG.
    if len(data) < 1024 or (data[-1024:-1020] != b'M1LV' and data[-8:-4] != b'M1LV'):
        return None
    x = struct.unpack_from('<256I', data, len(data) - 1024)
    if x[0] != 0x564C314D or x[1] != 1 or x[254:] != (x[0], 0xD9FF0000):
        raise ValueError('bad M1LV signature/version')
    n, main, raw_start = x[2], x[5], x[6]
    tail, raw_size = x[253], x[201]
    if (main < 4 or main + tail != len(data) or len(data) % 512 or n > 38
            or raw_start + raw_size + 1024 != tail or raw_size not in (0, 691200)
            or x[200] != (raw_start if raw_size else 0)
            or data[main-2:main] != b'\xff\xd9'):
        raise ValueError('bad M1LV size or boundary')
    previous_end = (-main) % 512
    for i in range(n):
        offset, size, age = x[8+3*i:11+3*i]
        if (offset < previous_end or (main + offset) % 512 or not 4 <= size <= 0x11800
                or offset + size > raw_start or age > 2200
                or data[main+offset+size-2:main+offset+size] != b'\xff\xd9'
                or data[main+offset:main+offset+2] != b'\xff\xd8'):
            raise ValueError(f'bad M1LV frame {i}')
        previous_end = offset + size
    return dict(main_bytes=main, main_sectors_512=(main + 511) // 512,
                appended_bytes=tail, live_frames=n, live_raw_bytes=raw_size,
                shot_to_index_ms=x[174])


def jpeg_info(data):
    if not data.startswith(b'\xff\xd8'):
        raise ValueError('missing JPEG SOI')
    info = dict(bytes=len(data), sectors_512=(len(data) + 511) // 512,
                sha256=hashlib.sha256(data).hexdigest(), ends_eoi=data.endswith(b'\xff\xd9'),
                note='Logical coverage only; not a write count or proof of file integrity.')
    try:
        info['live_index'] = _live_index(data)
        info['index_status'] = 'valid' if info['live_index'] else 'not_detected'
    except ValueError as error:
        info.update(index_status='invalid', index_error=str(error), live_index=None)
    return info


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('report', type=Path)
    parser.add_argument('jpeg', nargs='?', type=Path)
    args = parser.parse_args()
    try:
        result = decode(args.report.read_bytes())
        if args.jpeg:
            result['jpeg'] = jpeg_info(args.jpeg.read_bytes())
    except (OSError, ValueError) as error:
        parser.error(str(error))
    print(json.dumps(result, indent=2))


if __name__ == '__main__':
    main()
