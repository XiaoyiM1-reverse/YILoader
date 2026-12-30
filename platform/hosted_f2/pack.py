"""Package one exact 3.2-f2 PLUS reservation, including the zeroed guest slot."""
from pathlib import Path
import struct
import subprocess
import sys


def package(raw):
    size = 32 + len(raw)
    if size != 0x015F4020 - 0x015DA000 or any(raw[-0x10040:]):
        raise ValueError('wrong hosted image length or nonempty guest reservation')
    words = [0x4C50314D, 1, size, 0xC15DA000, 0xC15DA020, 0, 0x32662D32, 0]
    words[5] = (-sum(words) - sum(struct.unpack(f'<{len(raw)//4}I', raw))) & 0xFFFFFFFF
    return struct.pack('<8I', *words) + raw


def main(elf, nm, objdump):
    listing = subprocess.check_output([nm, '--defined-only', elf], text=True)
    symbols = {name: int(addr, 16) for addr, _, name in map(str.split, listing.splitlines())}
    expected = {'_start': 0x015DA020, 'guest': 0x415E4000, '__image_end': 0x015F4020}
    if any(symbols.get(k) != v for k, v in expected.items()):
        raise ValueError('unexpected f2 entry, guest slot or image end')
    for name in ('state', 'task', 'post_report', 'yl_entry', 'd_fat_run', 'yl_hosted_model_invoke'):
        if name not in symbols:
            raise ValueError(f'missing hosted symbol: {name}')
    with Path('YILoader.lst').open('wb') as stream:
        subprocess.run([objdump, '-h', '-d', elf], stdout=stream, check=True)
    Path('M1PLUS.BIN').write_bytes(package(Path('YILoader.bin').read_bytes()))


if __name__ == '__main__':
    main(*sys.argv[1:])
