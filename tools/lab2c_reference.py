"""Generate a Lab 2C C reference header from an offline whole-card image."""

import argparse
import hashlib
import ntpath
import os
from pathlib import Path, PureWindowsPath
import stat

SECTOR = 512


def local_path(path):
    # Reject device namespaces before even looking up filesystem metadata.
    name = str(path).replace('\\', '/').lower()
    reserved = (ntpath.isreserved(name) if hasattr(ntpath, 'isreserved')
                else PureWindowsPath(name).is_reserved())
    if reserved or name.startswith(('//', '/dev/', '/device/', '/??/')):
        raise ValueError('expected a local file, not a device path')
    return Path(path)


def sector_count(size, lba):
    count, remainder = divmod(size, SECTOR)
    if remainder or not 1 <= count <= 0xffffffff:
        raise ValueError('image must contain 1..UINT32_MAX whole 512-byte sectors')
    if not 0 <= lba < count:
        raise ValueError('absolute LBA outside image')
    return count


def generate(image, lba, output):
    image, output = local_path(image), local_path(output)
    if not stat.S_ISREG(image.lstat().st_mode):
        raise ValueError('expected a regular offline image')
    with image.open('rb', buffering=0) as src:
        info = os.fstat(src.fileno())
        if not stat.S_ISREG(info.st_mode):
            raise ValueError('expected a regular offline image')
        count = sector_count(info.st_size, lba)
        src.seek(lba * SECTOR)
        data = src.read(SECTOR)
        if len(data) != SECTOR:
            raise ValueError('short sector read')

    digest = hashlib.sha256(data).hexdigest()
    with output.open('x', encoding='ascii', newline='\n') as out:
        out.write('#ifndef LAB2C_REFERENCE_H\n#define LAB2C_REFERENCE_H\n')
        out.write(f'/* Sector SHA256: {digest} */\n')
        out.write(f'#define LAB2C_SECTOR_COUNT {count}u\n#define LAB2C_LBA {lba}u\n')
        out.write('static const unsigned char lab2c_reference[512] = {\n')
        for i in range(0, SECTOR, 16):
            out.write('    ' + ', '.join(f'0x{x:02x}' for x in data[i:i+16]) + ',\n')
        out.write('};\n#endif\n')
    return digest


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('image')
    parser.add_argument('--lba', type=lambda v: int(v, 0), required=True,
                        help='absolute zero-based sector number (decimal or 0x...)')
    parser.add_argument('-o', '--output', required=True, help='new header path')
    args = parser.parse_args()
    try:
        digest = generate(args.image, args.lba, args.output)
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    print(f'LBA {args.lba} SHA256: {digest}')


if __name__ == '__main__':
    main()
