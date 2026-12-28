"""Identify, provision or verify the 11-sector Lab2-C test area."""
import argparse
import json
import os
from pathlib import Path
import struct

from decode_lab2c import decode, SIZE

G_RAW_CARD = False

def layout(mbr, size):
    sectors, rem = divmod(size, 512)
    middle = sectors // 2
    if rem or not sectors or sectors & 1023 or sectors > 0xffffffff or middle + 10 >= sectors:
        raise ValueError('unsupported card capacity')
    if len(mbr) != 512 or mbr[510:] != b'\x55\xaa' or any(mbr[462:510]):
        raise ValueError('requires one primary MBR partition in slot 1')
    boot, kind = mbr[446], mbr[450]
    start, count = struct.unpack_from('<II', mbr, 454)
    if G_RAW_CARD:
        if boot not in (0, 0x80) or (sectors, middle, kind, start, count) != (15278080, 7639040, 0x0b, 8192, 15269888):
            raise ValueError('disk does not match the observed G: card layout')
    elif boot not in (0, 0x80) or kind not in (0x0b, 0x0c) or not (0 < start < middle) or not (0 < count <= middle - start):
        raise ValueError('FAT32 partition must end before midpoint')
    return sectors, middle


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('action', choices=('inspect', 'prepare', 'verify'))
    p.add_argument('device', help='whole physical test card, not a partition')
    p.add_argument('--dedicated-card', action='store_true', help='allow overwrite of exactly 11 sectors')
    p.add_argument('--payload', type=Path, default=Path(__file__).with_name('MIDPOINT-11-SECTORS.bin'))
    p.add_argument('--saved-area', type=Path, help='new file for 11 original sectors (required for prepare)')
    p.add_argument('--size-bytes', type=int, help='device size for Windows/raw handles without end seeking')
    a = p.parse_args()
    if a.action == 'prepare' and (not a.dedicated_card or not a.saved_area):
        p.error('prepare requires --dedicated-card and --saved-area')
    try:
        payload = a.payload.read_bytes()
        if len(payload) != 5632 or not payload.startswith(b'Lab2C midpoint v1\0') or any(payload[512:]):
            raise ValueError('wrong package payload')
        with open(a.device, 'r+b' if a.action == 'prepare' else 'rb', buffering=0) as f:
            mbr = f.read(512)
            try:
                measured = f.seek(0, os.SEEK_END)
            except OSError:
                measured = 0
            # Win32 raw disk seek-to-end may give zero, a misleading value,
            # or fail; use the exact Get-Disk size passed by the operator.
            raw_windows = os.name == 'nt' and a.device.lower().startswith('\\\\.\\physicaldrive')
            if measured and a.size_bytes and measured != a.size_bytes and not raw_windows:
                raise ValueError('supplied size differs from device size')
            sectors, middle = layout(mbr, (a.size_bytes if raw_windows else measured or a.size_bytes) or 0)
            f.seek(middle * 512)
            area = f.read(len(payload))
            if len(area) != len(payload):
                raise ValueError('short midpoint read')
            print(f'{sectors} sectors; reference LBA {middle}; report LBA {middle+1}..{middle+10}')
            if a.action == 'prepare':
                with a.saved_area.open('xb') as backup:
                    backup.write(area)
                    backup.flush()
                    os.fsync(backup.fileno())
                f.seek(middle * 512)
                if f.write(payload) != len(payload):
                    raise ValueError('short midpoint write')
                os.fsync(f.fileno())
                f.seek(middle * 512)
                if f.read(len(payload)) != payload:
                    raise ValueError('prepare readback mismatch')
            if a.action == 'verify':
                if area[:512] != payload[:512] or any(area[512 + SIZE:]):
                    raise ValueError('reference marker or report padding mismatch')
                report = decode(area[512:512 + SIZE], payload[:512], middle)
                print(json.dumps(report, ensure_ascii=False, indent=2))
                return 0 if report['passed'] and report['version'] == 2 and report['sectors'] == sectors else 1
    except (OSError, ValueError) as exc:
        p.exit(1, f'{exc}\n')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
