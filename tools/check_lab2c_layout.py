"""Read-only layout preflight for a dedicated Lab2-C raw card baseline."""

import argparse
import hashlib
import json
from pathlib import Path
import stat
import struct

CARD_BLOCKS = 10  # Lab2-C reserved report extent, in 512-byte blocks.


def read_layout(image, source_lba, report_lba, *, unarmed=False):
    """Accept only one MBR FAT32 primary, with both extents in its trailing gap."""
    if not stat.S_ISREG(image.stat().st_mode):
        raise ValueError('baseline must be a regular whole-card image')
    with image.open('rb') as raw:
        size = raw.seek(0, 2)
        sectors, remainder = divmod(size, 512)
        if remainder or not 1024 <= sectors <= 0xffffffff or sectors % 1024:
            raise ValueError('invalid 512-byte card geometry for CSD v2')

        def sector(lba):
            raw.seek(lba * 512)
            data = raw.read(512)
            if len(data) != 512:
                raise ValueError('short read from card image')
            return data

        mbr = sector(0)
        if mbr[510:] != b'\x55\xaa':
            raise ValueError('missing MBR signature')
        if any(sector(lba).startswith(b'EFI PART') for lba in (1, sectors - 1)):
            raise ValueError('GPT headers are outside this layout profile')
        entries = [mbr[i:i + 16] for i in range(446, 510, 16)]
        used = [e for e in entries if any(e)]
        if len(used) != 1 or used[0][0] not in (0, 0x80) or used[0][4] not in (0x0b, 0x0c):
            raise ValueError('expected exactly one FAT32 primary MBR partition')
        start, length = struct.unpack_from('<II', used[0], 8)
        end = start + length
        if not start or not length or end > sectors:
            raise ValueError('partition outside card geometry')
        vbr = sector(start)
        reserved = struct.unpack_from('<H', vbr, 14)[0]
        fats = vbr[16]
        volume, fat_size = struct.unpack_from('<II', vbr, 32)
        fsinfo, backup = struct.unpack_from('<HH', vbr, 48)
        if (vbr[0] not in (0xeb, 0xe9) or vbr[510:] != b'\x55\xaa'
                or struct.unpack_from('<H', vbr, 11)[0] != 512
                or struct.unpack_from('<H', vbr, 17)[0] != 0
                or struct.unpack_from('<H', vbr, 19)[0] != 0
                or struct.unpack_from('<H', vbr, 22)[0] != 0
                or not 0 < volume <= length or not fat_size
                or not reserved or fats not in (1, 2)
                or reserved + fats * fat_size >= volume):
            raise ValueError('FAT32 volume header disagrees with the partition')
        if any(p not in (0, 0xffff) and p >= reserved for p in (fsinfo, backup)):
            raise ValueError('FAT32 metadata points outside the reserved sectors')
        if (fsinfo not in (0, 0xffff) and backup not in (0, 0xffff)
                and backup + fsinfo >= reserved):
            raise ValueError('FAT32 backup FSInfo points outside the reserved sectors')
        if not end <= source_lba < sectors or not end <= report_lba <= sectors - CARD_BLOCKS:
            raise ValueError('source and report must fit in the trailing unpartitioned gap')
        if report_lba <= source_lba < report_lba + CARD_BLOCKS:
            raise ValueError('source overlaps the report extent')
        reference = sector(source_lba)
        if unarmed and any(reference):
            raise ValueError('unarmed reference extent must be zeroed')
        if not unarmed and not any(reference):
            raise ValueError('source must contain a prepared per-run reference')
        if any(any(sector(lba)) for lba in range(report_lba, report_lba + CARD_BLOCKS)):
            raise ValueError('baseline report extent must be fully zeroed')
    return {'sectors': sectors, 'fat32_start_lba': start, 'fat32_end_lba_exclusive': end,
            'source_lba': source_lba, 'report_lba': report_lba, 'report_blocks': CARD_BLOCKS,
            'reference_sha256': hashlib.sha256(reference).hexdigest()}, reference


def check_layout(image, source_lba, report_lba):
    return read_layout(image, source_lba, report_lba)[0]


def binding_header(image, source_lba, report_lba):
    layout, reference = read_layout(image, source_lba, report_lba)
    lines = ['/* Generated from a checked Lab2-C baseline; layout only, not handoff evidence. */',
             '#ifndef LABC2_CARD_BINDING_H', '#define LABC2_CARD_BINDING_H', '#include <stdint.h>']
    for key in ('sectors', 'source_lba', 'report_lba', 'report_blocks'):
        lines.append(f'#define LC_BIND_{key.upper()} {layout[key]}u')
    lines += [f'/* Reference SHA-256: {layout["reference_sha256"]} */',
              'static const uint8_t lc_bound_reference[512] = {']
    lines.extend('    ' + ', '.join(f'0x{x:02x}' for x in reference[i:i + 16]) + ','
                 for i in range(0, len(reference), 16))
    return '\n'.join(lines + ['};', '#endif'])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('baseline', type=Path)
    parser.add_argument('--source-lba', required=True, type=lambda s: int(s, 0))
    parser.add_argument('--report-lba', required=True, type=lambda s: int(s, 0))
    parser.add_argument('--emit-c-header', action='store_true',
                        help='emit checked build input to stdout instead of JSON')
    args = parser.parse_args()
    try:
        if args.emit_c_header:
            print(binding_header(args.baseline, args.source_lba, args.report_lba))
        else:
            print(json.dumps(check_layout(args.baseline, args.source_lba, args.report_lba), indent=2))
    except (OSError, ValueError) as exc:
        parser.error(str(exc))


if __name__ == '__main__':
    main()
