"""Check ARM experiment ELF layout and report its image body length."""
import argparse
import subprocess
from pathlib import Path

BASE = 0x015DA000
ENTRY = BASE + 0x20
SAFE_END = 0x015FEFFF
MAX_IMAGE = 77488


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--experiment', choices=('lab1', 'b619'), required=True)
    parser.add_argument('--elf', type=Path, required=True)
    parser.add_argument('--body', type=Path, required=True)
    args = parser.parse_args()
    nm = 'arm-none-eabi-nm'
    result = subprocess.run([nm, '-n', str(args.elf)], check=True, capture_output=True, text=True)
    symbols = {}
    for row in result.stdout.splitlines():
        parts = row.split(maxsplit=2)
        if len(parts) == 3:
            try: symbols[parts[2]] = int(parts[0], 16)
            except ValueError: pass
    required = ('_start', 'yl_entry', '__image_end')
    missing = [name for name in required if name not in symbols]
    if missing: raise SystemExit('Missing ELF symbols: ' + ', '.join(missing))
    body = args.body.read_bytes()
    end = ENTRY + len(body)
    if symbols['_start'] != ENTRY or symbols['__image_end'] != end or len(body) % 4:
        raise SystemExit('ELF entry/image-end does not match body')
    if end > SAFE_END + 1 or len(body) + 32 > MAX_IMAGE:
        raise SystemExit('ELF exceeds conservative M1PLUS image bounds')
    if args.experiment == 'lab1':
        slot = symbols.get('slot')
        if slot is None or slot % 32 or slot + 544 != end or body[-544:] != bytes(544):
            raise SystemExit('Lab1 file-backed code/report slot layout mismatch')
    else:
        required_b619 = ('main', 'sdk_enter', 'yl_entry', 'm1_timer_wait', 'slot')
        missing = [name for name in required_b619 if name not in symbols]
        if missing: raise SystemExit('Missing B619 symbols: ' + ', '.join(missing))
        slot = symbols['slot']
        if not all(ENTRY < symbols[n] < slot for n in required_b619[:-1]) or slot % 32 or slot + 8480 != end or body[-8480:] != bytes(8480):
            raise SystemExit('B619 file-backed slot layout mismatch')
    print(f'{args.experiment}: entry={symbols["_start"]:#010x} end={end:#010x} body={len(body)} slot={slot:#010x}')


if __name__ == '__main__':
    main()
