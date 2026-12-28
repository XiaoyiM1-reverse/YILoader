"""Generate Lab1's fixed 512-byte test MAIN include."""
from pathlib import Path
import sys
import tempfile


def main(source, destination):
    data = Path(source).read_bytes()
    if not data or len(data) > 512 or len(data) % 4:
        raise SystemExit(f'Invalid Lab1 MAIN length: {len(data)}')
    words = ','.join(f'0x{x:08x}u' for x in __import__('struct').unpack('<128I', data.ljust(512, b'\0')))
    Path(destination).write_text('static const uint32_t expected[128] = {' + words + '};\n', encoding='ascii')


if __name__ == '__main__':
    main(sys.argv[1], sys.argv[2])
