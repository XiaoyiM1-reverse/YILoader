#!/usr/bin/env python3
"""Build the fail-closed SDK-owned admission-gate image for 3.2-f2.

The image invokes the public m1_sd_owner boundary through a module task.  It
checks the SDK-owned refusal path and untouched evidence only.  It has no M1
handoff backend and cannot read a card.
"""
from project_paths import SDK_ROOT
import hashlib
import re
import struct
import zipfile

import build_lab as lab

b = lab.b
ROOT = b.ROOT
SDK = SDK_ROOT
OUT = ROOT / 'out' / 'lab2c_owner_gate'
# ARM GCC uses short enums: sd_probe_report is 16 bytes, evidence is 3096 bytes,
# m1_sd_owner is 100 bytes, and the owner-gate report is 53 words (212 bytes).
AREA_BYTES = 8 * 4 + 4096 + 8 * 4 + 3096 + 100 + 53 * 4


def write_package(path, image):
    """Write deterministic metadata so rebuilding produces the same package hash."""
    with zipfile.ZipFile(path, 'w') as archive:
        for name, data in (('YILOG/', b''), ('M1PLUS.BIN', image)):
            info = zipfile.ZipInfo(name, (2026, 1, 1, 0, 0, 0))
            info.create_system = 3
            info.compress_type = zipfile.ZIP_STORED
            is_dir = name.endswith('/')
            info.external_attr = ((0o040755 if is_dir else 0o100644) << 16) | (0x10 if is_dir else 0)
            archive.writestr(info, data)


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    lab.out = OUT
    for key in ('TEMP', 'TMP', 'TMPDIR'):
        lab.os.environ[key] = str(OUT)
    src = ROOT / 'src'
    body, symbols = lab.build(
        'lab2c_owner_gate',
        [src / 'boot02_entry.S', src / 'lab2c_owner_gate.c',
         SDK / 'bsp' / 'sd' / 'src' / 'sd_probe.c', SDK / 'bsp' / 'sd' / 'src' / 'sd_poll.c',
         SDK / 'bsp' / 'sd' / 'src' / 'm1_sd_owner.c', SDK / 'bsp' / 'sd' / 'src' / 'm1_sd_probe.c',
         SDK / 'bsp' / 'sd' / 'src' / 'm1_sd.c'],
        ['-I' + str(SDK / 'bsp' / 'include'),
         '-I' + str(SDK / 'bsp' / 'sd' / 'include'),
         '-T', str(b.LINKER_SCRIPT)],
    )
    listing = (OUT / 'lab2c_owner_gate.lst').read_text(encoding='utf-8')
    for line in listing.splitlines():
        match = re.search(r'\s([0-9a-f]+):\s+[0-9a-f]+\s+([a-z][a-z0-9.]*)\s', line)
        if match and re.match(r'str|stm', match.group(2)) and (int(match.group(1), 16) >> 20) == 0x21:
            raise ValueError('SDK owner gate contains a direct 0x21xxxxxx store instruction')
    size = len(body) + 32
    required = ('_start', 'main', 'yl_entry', 'slot', 'm1_sd_owner_init',
                'm1_sd_owner_probe_evidence', 'm1_sd_probe_init',
                'm1_sd_prepare', 'sd_probe_sector_evidence', 'sd_probe_passed')
    if not (
        all(name in symbols for name in required)
        and symbols['_start'] == b.ENTRY
        and b.ENTRY < symbols['main'] < symbols['slot']
        and b.ENTRY < symbols['yl_entry'] < symbols['slot']
        and symbols['slot'] % 32 == 0
        and symbols['slot'] + AREA_BYTES == symbols['__image_end']
        and b.ENTRY + len(body) == symbols['__image_end']
        and size <= min(77488, b.PLUSMAX)
        and symbols['__image_end'] <= b.SAFE_BODY_END + 1
    ):
        raise ValueError('invalid SDK owner gate image layout')

    header = [b.MAGIC, 1, size, b.CACHED_BASE, b.CACHED_ENTRY, 0, b.FOR_F2, 0]
    header[5] = (-sum(header) - sum(struct.unpack(f'<{len(body)//4}I', body))) & 0xffffffff
    image = struct.pack('<8I', *header) + body
    digest = hashlib.sha256(image).hexdigest()
    (OUT / 'M1PLUS.BIN').write_bytes(image)
    (OUT / 'M1PLUS.sha256.txt').write_text(digest + '  M1PLUS.BIN\n', encoding='ascii')
    write_package(OUT / 'YILoader-Lab2C-Owner-Gate.zip', image)
    print(f'image={size} slot=0x{symbols["slot"]:08x} sha256={digest}')
    print('mode=fail-closed-sdk-owner-gate; no SDHCI access is authorized')


if __name__ == '__main__':
    main()
