"""Build paired 3.2-f2 lab artifacts; no device access."""
import hashlib
import os
import re
import struct
import zipfile
import build_boot02_r0 as b

out = b.ROOT / 'out/lab1'
flags = ['-mcpu=arm926ej-s', '-marm', '-mfloat-abi=soft', '-Os', '-Wall', '-Wextra',
         '-Werror', '-ffreestanding', '-fno-builtin', '-fno-stack-protector', '-nostdlib',
         '-Wl,--build-id=none', '-Wl,--no-warn-rwx-segments', '-I'+str(out)]


def build(name, sources, link, *, allow_system_instructions=False):
    elf = str(out / (name + '.elf'))
    raw = out / (name + '.bin')
    b.run(['arm-none-eabi-gcc', *flags, *link, *map(str, sources), '-o', elf], quiet=True)
    b.run(['arm-none-eabi-objcopy', '-O', 'binary', elf, str(raw)], quiet=True)
    def query(*args):
        return b.run([*args, elf], capture=True, quiet=True).stdout
    listing = query('arm-none-eabi-objdump', '-d', '-m', 'armv5te')
    (out / (name+'.lst')).write_text(listing, encoding='utf-8')
    if query('arm-none-eabi-nm', '-u').strip() or (
            not allow_system_instructions and re.search(r'\b(msr|mcr|mrc)\b', listing)):
        raise ValueError('unexpected imports or control instructions')
    syms = {k: int(v, 16) for v, k in re.findall(r'^(\w+) \w (\S+)$', query('arm-none-eabi-nm','-n'), re.M)}
    return raw.read_bytes(), syms


def main():
    out.mkdir(parents=True, exist_ok=True)
    for key in ('TEMP', 'TMP', 'TMPDIR'):
        os.environ[key] = str(out)
    src = b.ROOT / 'src'
    code, s = build('stage', [src/'lab_main.c'], ['-Wl,-Ttext=0,-e,lab_main'])
    if s['lab_main'] != 0 or not 0 < len(code) <= 512 or len(code)%4:
        raise ValueError('invalid stage')
    sector = code.ljust(512, b'\0')
    words = ','.join(hex(n) for n in struct.unpack('<128I', sector))
    (out/'expected.inc').write_text('static const uint32_t expected[] = {'+words+'};\n', encoding='ascii')
    body, s = build('loader', [src/'boot02_entry.S', src/'lab_loader.c'], ['-T', str(b.LINKER_SCRIPT)])
    total = 32 + len(body)
    if not (s['_start'] == b.ENTRY <= s['yl_entry'] < s['slot'] and s['slot']%32 == 0
            and s['slot']+544 == s['__image_end'] == b.BASE+total <= b.SAFE_BODY_END+1
            and total <= b.PLUSMAX and body[-544:] == bytes(544)):
        raise ValueError('invalid RAM layout')
    h = [b.MAGIC, 1, total, b.CACHED_BASE, b.CACHED_ENTRY, 0, b.FOR_F2, 0]
    h[5] = (-sum(h)-sum(struct.unpack(f'<{len(body)//4}I',body))) & 0xffffffff
    files = {'M1PLUS.BIN':struct.pack('<8I', *h)+body, 'YLMAIN.BIN':sector}
    with zipfile.ZipFile(out/'YILoader-Lab1.zip', 'w') as z:
        z.writestr(zipfile.ZipInfo('YILOG/'), b'')
        for name, data in files.items():
            (out/name).write_bytes(data)
            z.writestr(zipfile.ZipInfo(name), data)
            print(name, len(data), hashlib.sha256(data).hexdigest())
    print('test MAIN entry',hex(s['slot']))


if __name__ == '__main__':
    main()
