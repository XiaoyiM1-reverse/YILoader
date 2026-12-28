"""Build separate RAM-only and opt-in UART3 LabC1 packages for 3.2-f2."""
import hashlib
import struct
import zipfile

import build_lab as lab

b = lab.b
out = b.ROOT / 'out/labc1'
src = b.ROOT / 'src'


def main():
    for mode, uart in [('ram', 0), ('uart3', 1)]:
        lab.out = out / mode
        lab.out.mkdir(parents=True, exist_ok=True)
        for key in ('TEMP', 'TMP', 'TMPDIR'):
            lab.os.environ[key] = str(lab.out)
        body, s = lab.build('labc1', [src/'boot02_entry.S', src/'b619_entry.S', src/'labc1.c'],
                            [f'-DLABC1_UART={uart}', '-T', str(b.LINKER_SCRIPT)])
        size = len(body) + 32
        if not (not size % 4 and s['_start'] == b.ENTRY and all(
                b.ENTRY < s[n] < s['slot'] for n in ('main', 'sdk_enter', 'yl_entry'))
                and s['slot'] % 32 == 0 and body[-8480:] == bytes(8480)
                and s['slot'] + 8480 == s['__image_end'] == b.BASE + size <= b.SAFE_BODY_END + 1
                and size <= min(77488, b.PLUSMAX)):
            raise ValueError('invalid LabC1 image layout')
        head = [b.MAGIC, 1, size, b.CACHED_BASE, b.CACHED_ENTRY, 0, b.FOR_F2, 0]
        head[5] = (-sum(head) - sum(struct.unpack(f'<{len(body)//4}I', body))) & 0xffffffff
        image = struct.pack('<8I', *head) + body
        (lab.out/'M1PLUS.BIN').write_bytes(image)
        path = out/f'YILoader-LabC1-{mode.upper()}.zip'
        with zipfile.ZipFile(path, 'w') as z:
            z.writestr(zipfile.ZipInfo('M1PLUS.BIN'), image)
        addr = s['slot'] + 0x40000000
        print(f'{path.name}: {size} bytes, report={addr:#x}, transport={addr+200:#x}')
        print(f'SHA256 {hashlib.sha256(path.read_bytes()).hexdigest()}')


if __name__ == '__main__':
    main()
