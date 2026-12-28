"""Build the single Lab2-C SD read/write package for 3.2-f2."""
import argparse
import hashlib
import secrets
from pathlib import Path
from project_paths import SDK_ROOT
import struct
import zipfile

import build_lab as lab
from tools.check_lab2c_layout import binding_header

b = lab.b
SRC = b.ROOT / 'src'
SDK = SDK_ROOT
BACKEND = SRC / 'lab2c_f2_backend.c'


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('baseline', nargs='?', type=Path, help='optional bound-card whole image')
    parser.add_argument('--source-lba', type=lambda s: int(s, 0))
    parser.add_argument('--report-lba', type=lambda s: int(s, 0))
    parser.add_argument('--g-raw-card', action='store_true', help='test only: exact observed G: layout, midpoint inside partition')
    parser.add_argument('--diag-from', type=Path, help='reuse a G-RAW package marker and add warm-reboot diagnostics')
    args = parser.parse_args()
    if args.g_raw_card and args.baseline is not None:
        parser.error('--g-raw-card uses its own fixed geometry')
    if args.diag_from and not args.g_raw_card:
        parser.error('--diag-from requires --g-raw-card')
    if not BACKEND.is_file():
        parser.error(f'missing 3.2-f2 hardware backend: {BACKEND.name}')
    marker = None
    if args.baseline is None:
        if args.source_lba is not None or args.report_lba is not None:
            parser.error('omit both LBAs in midpoint mode')
        if args.diag_from:
            with zipfile.ZipFile(args.diag_from) as source:
                payload = source.read('MIDPOINT-11-SECTORS.bin')
                if (len(payload)!=5632 or not payload.startswith(b'Lab2C midpoint v1\0') or
                    any(payload[512:]) or payload[:512] not in source.read('M1PLUS.BIN')):
                    parser.error('invalid source G-RAW binding')
            marker = payload[:512]
        else:
            marker = b'Lab2C midpoint v1\0' + secrets.token_bytes(494)
        assert len(marker) == 512
        header = ('#define LC_BIND_SECTORS 0u\n#define LC_BIND_SOURCE_LBA 0u\n'
                  '#define LC_BIND_REPORT_LBA 0u\n#define LC_BIND_REPORT_BLOCKS 10u\n'
                  'static const uint8_t lc_bound_reference[512] = {' +
                  ','.join(map(str, marker)) + '};')
        if args.diag_from:
            tag = int.from_bytes(hashlib.sha256(b'G-RAW-DIAG-1'+marker).digest()[:4], 'little')
            header += f'\n#define LC_DIAG_TAG 0x{tag:08x}u'
    else:
        if args.source_lba is None or args.report_lba is None:
            parser.error('bound mode requires both LBAs')
        try:
            header = binding_header(args.baseline, args.source_lba, args.report_lba)
        except (OSError, ValueError) as exc:
            parser.error(str(exc))

    lab.out = b.ROOT / 'out/lab2c_card'
    lab.out.mkdir(parents=True, exist_ok=True)
    for key in ('TEMP', 'TMP', 'TMPDIR'):
        lab.os.environ[key] = str(lab.out)
    (lab.out / 'lab2c_card_binding.h').write_text(header + '\n', encoding='ascii')
    body, sym = lab.build('lab2c_card', [
        SRC / 'boot02_entry.S', SRC / 'lab2c_card_entry.c',
        BACKEND, SRC / 'lab2c_flow.c', SRC / 'lab2c_handoff.c', SRC / 'lab2c_f2_volume.c',
        SRC / 'lab2c_f2_timer.c',
        SDK / 'bsp/sd/src/m1_sd.c', SDK / 'bsp/sd/src/sd_poll.c',
    ], ['-I' + str(lab.out), '-I' + str(SDK / 'bsp/include'),
        '-I' + str(SDK / 'bsp/sd/include'), '-T', str(b.LINKER_SCRIPT),
         *(['-DLC_G_RAW_CARD'] if args.g_raw_card else []),
         *(['-DLC_DIAG'] if args.diag_from else [])],
        allow_system_instructions=True)
    size = len(body) + 32
    if not (sym['_start'] == b.ENTRY and sym['__image_end'] == b.BASE + size
            and not size % 4 and size <= min(77488, b.PLUSMAX)
            and sym['__image_end'] <= b.SAFE_BODY_END + 1
            and b.ENTRY <= sym['lc_card_slot'] <= sym['__image_end'] - 9288):
        raise ValueError('invalid Lab2-C M1PLUS image layout')
    if args.diag_from and sym['__image_end'] > 0x015ec800:
        raise ValueError('image overlaps warm-reboot diagnostic slots')
    words = [b.MAGIC, b.VERSION, size, b.CACHED_BASE, b.CACHED_ENTRY, 0, b.FOR_F2, 0]
    words[5] = (-sum(words) - sum(struct.unpack(f'<{len(body)//4}I', body))) & 0xffffffff
    image = struct.pack('<8I', *words) + body
    digest = hashlib.sha256(image).hexdigest()
    variant = 'G-RAW-' if args.g_raw_card else ''
    if args.diag_from:
        variant += 'DIAG-'
    package = lab.out / f'YILoader-Lab2C-3.2-f2-{variant}{digest[:12]}.zip'
    with zipfile.ZipFile(package, 'x') as archive:
        archive.writestr(zipfile.ZipInfo('M1PLUS.BIN'), image)
        if marker is not None:
            archive.writestr('MIDPOINT-11-SECTORS.bin', marker + bytes(5120))
            if args.g_raw_card:
                tool = (b.ROOT / 'tools' / 'midpoint_card.py').read_text(encoding='utf-8')
                archive.writestr('midpoint_card.py', tool.replace('G_RAW_CARD = False', 'G_RAW_CARD = True', 1))
                if args.diag_from:
                    archive.write(b.ROOT / 'docs' / 'LAB2C-G-DIAG.txt', 'README.txt')
                    archive.write(b.ROOT / 'tools' / 'decode_lc2diag.py', 'decode_lc2diag.py')
                else:
                    archive.write(b.ROOT / 'docs' / 'LAB2C-G-RAW.txt', 'README.txt')
            else:
                archive.write(b.ROOT / 'tools' / 'midpoint_card.py', 'midpoint_card.py')
                archive.write(b.ROOT / 'docs' / 'LAB2C-FIRST-WRITE.txt', 'README.txt')
            archive.write(b.ROOT / 'tools' / 'decode_lab2c.py', 'decode_lab2c.py')
            archive.write(b.ROOT / 'tools' / 'check_lab2c_layout.py', 'check_lab2c_layout.py')
    print(f'{package}: M1PLUS.BIN {size} bytes, SHA-256 {digest}')


if __name__ == '__main__':
    main()
