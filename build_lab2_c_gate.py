#!/usr/bin/env python3
"""Build the fail-closed Lab2-C firmware scaffold for 3.2-f2."""
from project_paths import SDK_ROOT
import hashlib
import re
import struct
import zipfile

import build_lab as lab

b = lab.b
ROOT = b.ROOT
SDK = SDK_ROOT
OUT = ROOT / 'out' / 'lab2_c_gate'


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    lab.out = OUT
    for key in ('TEMP', 'TMP', 'TMPDIR'):
        lab.os.environ[key] = str(OUT)
    src = ROOT / 'src'
    body, symbols = lab.build(
        'lab2_c_gate',
        [src / 'boot02_entry.S', src / 'lab2_c_gate.c',
         SDK / 'bsp' / 'sd' / 'src' / 'sd_probe.c', SDK / 'bsp' / 'sd' / 'src' / 'sd_poll.c'],
        ['-I' + str(SDK / 'bsp' / 'include'),
         '-I' + str(SDK / 'bsp' / 'sd' / 'include'),
         '-T', str(b.LINKER_SCRIPT)],
    )
    listing = (OUT / 'lab2_c_gate.lst').read_text(encoding='utf-8')
    for line in listing.splitlines():
        match = re.search(r'\s([0-9a-f]+):\s+[0-9a-f]+\s+([a-z][a-z0-9.]*)\s', line)
        if match and re.match(r'str|stm', match.group(2)) and (int(match.group(1), 16) >> 20) == 0x21:
            raise ValueError('Lab2-C gate contains an SD/MMIO store instruction')
    size = len(body) + 32
    if not (
        symbols['_start'] == b.ENTRY
        and b.ENTRY < symbols['main'] < symbols['slot']
        and b.ENTRY < symbols['yl_entry'] < symbols['slot']
        and symbols['slot'] % 32 == 0
        and symbols['slot'] + 8 * 4 + 4096 + 8 * 4 + 17 * 4 == symbols['__image_end']
        and b.ENTRY + len(body) == symbols['__image_end']
        and size <= min(77488, b.PLUSMAX)
        and symbols['__image_end'] <= b.SAFE_BODY_END + 1
    ):
        raise ValueError('invalid Lab2-C gate image layout')

    header = [b.MAGIC, 1, size, b.CACHED_BASE, b.CACHED_ENTRY, 0, b.FOR_F2, 0]
    header[5] = (-sum(header) - sum(struct.unpack(f'<{len(body)//4}I', body))) & 0xffffffff
    image = struct.pack('<8I', *header) + body
    bin_path = OUT / 'M1PLUS.BIN'
    bin_path.write_bytes(image)
    (OUT / 'M1PLUS.sha256.txt').write_text(hashlib.sha256(image).hexdigest() + '  M1PLUS.BIN\n', encoding='ascii')
    zip_path = OUT / 'YILoader-Lab2-C-Gate.zip'
    with zipfile.ZipFile(zip_path, 'w') as archive:
        archive.writestr('YILOG/', b'')
        archive.writestr('M1PLUS.BIN', image)
    print(f'image={size} slot=0x{symbols["slot"]:08x} sha256={hashlib.sha256(image).hexdigest()}')
    print('mode=fail-closed-deny-only; no SDHCI read is issued')


if __name__ == '__main__':
    main()
