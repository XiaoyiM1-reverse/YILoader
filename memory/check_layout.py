"""Offline ARM ELF accounting. No load, execution or hardware authorization."""
import argparse
import json
import struct
from pathlib import Path

BASE = 0x015DA000
PLUS = 0xFD000
HEADER = 32
PACKAGE = 77488
FILE = 65536
SLOT_BASE = 0x015E2000
MODULE_STACK = 4096
GUARD = 32
LEVELS = {f'L{i}': k * 1024 for i, k in enumerate((20, 64, 256, 512, 768))}
D2_FIXED = 46208 - LEVELS['L0']  # already includes header and D2 stack
VIEWS = ((0, 0x10000000), (0x40000000, 0x60000000), (0xC0000000, 0xE0000000))


def require(ok, message):
    if not ok:
        raise ValueError(message)


def physical(addr, size):
    for start, end in VIEWS:
        if start <= addr < end and 0 < size <= end - addr:
            return addr - start
    raise ValueError('invalid or crossing alias range')


def budgets(fixed=D2_FIXED, extra=0):
    require(fixed >= HEADER and extra >= 0 and (fixed | extra) % 4 == 0,
            'resident and extra must be nonnegative aligned byte counts including header')
    rows = {}
    for level, slot in LEVELS.items():
        total = fixed + extra + slot
        require(BASE + total <= 0xFFFFFFFF, 'budget address overflow')
        rows[level] = dict(slot=slot, total=total, end_p=BASE + total,
                           package_free=PACKAGE - total, old_body_free=148 * 1024 - total,
                           plus_free=PLUS - total)
    return rows


def parse(data, absolute=False):
    """ELF32 program headers only; mirrors SDK static ARM restrictions."""
    require(52 <= len(data) <= (32 * 1024 * 1024 if absolute else FILE), 'ELF file size')
    ident, typ, machine, ver, entry, ph, _, flags, eh, ps, count = struct.unpack_from(
        '<16sHHIIIIIHHH', data)
    require(ident[:9] == b'\x7fELF\x01\x01\x01\x00\x00' and
            (typ, machine, ver, eh, ps) == (2, 40, 1, 52, 32) and
            flags in (0x05000000, 0x05000200), 'expected static little-endian ARM ELF32 EABI5')
    require(0 < count <= 32 and ph >= eh and ph % 4 == 0 and ph + count * ps <= len(data),
            'invalid program header table')
    code, width = entry & ~1, 2 if entry & 1 else 4
    require(code % width == 0, 'entry alignment')
    found = False
    loads = []
    for i in range(count):
        kind, off, va, pa, files, mem, perm, align = struct.unpack_from('<8I', data, ph + i * ps)
        if not kind:
            continue
        require(off + files <= len(data), 'truncated file interval')
        if kind != 1:
            require(kind in (4, 6, 0x70000001, 0x6474E551), 'unsupported program header')
            continue
        require(files <= mem and perm <= 7 and (align <= 1 or
                (align & (align - 1) == 0 and (va - off) % align == 0)), 'invalid LOAD')
        if not mem:
            continue
        require(len(loads) < 16, 'too many LOAD segments')
        if absolute:
            p = physical(va, mem)
            require(physical(pa, mem) == p, 'VMA/LMA mismatch')
            require(BASE + HEADER <= p and p + mem <= BASE + PLUS, 'outside PLUS body')
        else:
            # yl_stage uses logical offsets, not a physical alias map.
            require(va == pa and va + mem <= LEVELS['L0'], 'MAIN outside L0 or VMA/LMA mismatch')
            p = va
        require(all(p >= s['end'] or p + mem <= s['start'] for s in loads), 'LOAD overlap')
        if perm & 1 and va <= code and code + width <= va + files:
            found = True
        loads.append(dict(vma=va, lma=pa, start=p, end=p + mem, offset=off,
                          files=files, zero=mem - files, flags=perm))
    require(found, 'entry not in file-backed executable bytes')
    return entry, sorted(loads, key=lambda s: s['start'])


def check_monitor(data):
    """Each reservation has its own PT_LOAD in profiles/monitor.ld."""
    entry, loads = parse(data, absolute=True)
    roles = ('text', 'rw', 'stack_low', 'stack', 'stack_high', 'slot_low', 'slot', 'slot_high')
    require(entry == BASE + HEADER and len(loads) == len(roles), 'Monitor entry or region count')
    cursor = entry
    ph = struct.unpack_from('<I', data, 28)[0]
    file_end = ph + 32 * struct.unpack_from('<H', data, 44)[0]
    for role, s in zip(roles, loads):
        s['role'] = role
        require(s['offset'] >= file_end, f'{role}: overlapping or reordered file data')
        file_end = s['offset'] + s['files']
        require(s['start'] == cursor and s['lma'] == cursor and not s['zero'],
                f'{role}: expected contiguous, low-LMA file backing')
        text = role == 'text'
        require(s['vma'] == cursor + (0 if text else 0x40000000) and
                s['flags'] == (5 if text else 6) and s['end'] % 32 == 0,
                f'{role}: alias, permissions or alignment')
        if role in ('stack', 'slot'):
            require(s['files'] == (8192 if role == 'stack' else LEVELS['L0']), f'{role} size')
            require(not any(data[s['offset']:file_end]), f'{role} initialization')
            if role == 'slot':
                require(cursor == SLOT_BASE, 'slot moved')
        elif role.endswith(('_low', '_high')):
            off = s['offset']
            require(s['files'] == 32 and data[off:off + 32] == b'\xa5' * 32, f'{role} guard')
        cursor = s['end']
    total = cursor - BASE
    require(total <= PACKAGE, 'Monitor exceeds package limit')
    return dict(package=total, resident=total - LEVELS['L0'], loads=loads)


def check_main(data):
    entry, loads = parse(data)
    span = loads[-1]['end']
    return dict(entry=entry, file=len(data), span=span, slot_free=LEVELS['L0'] - span, loads=loads)


def check_module(data):
    require(len(data) <= FILE, 'module file size')
    entry, loads = parse(data, absolute=True)
    end = SLOT_BASE + LEVELS['L0']
    stack = end - MODULE_STACK
    require(SLOT_BASE <= loads[0]['start'] and loads[-1]['end'] <= stack,
            'outside module image area or overlaps private stack')
    require(entry % 4 == 0, 'module requires a word-aligned ARM entry')
    for s in loads:
        require(s['vma'] == s['lma'] == s['start'], 'module requires low identity mapping')
        require((s['flags'] & 3) != 3, 'module W+X segment')
    return dict(entry=entry, file=len(data), image_free=stack - loads[-1]['end'],
                stack_start=stack + GUARD, stack_top=end - GUARD,
                guard_bytes_each=GUARD, loads=loads)


def read(path, limit):
    with path.open('rb') as stream:
        return stream.read(limit + 1)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--monitor', type=Path, help='ELF linked with profiles/monitor.ld')
    guest = parser.add_mutually_exclusive_group()
    guest.add_argument('--main', type=Path, help='logical, zero-based MAIN ELF')
    guest.add_argument('--module', type=Path, help='fixed-address module ELF, separate private stack')
    parser.add_argument('--extra', type=int, default=0, help='additional aligned resident bytes')
    parser.add_argument('--level', choices=LEVELS, default='L0', help='L1+ are projections only')
    args = parser.parse_args()
    report = {'selected': args.level, 'basis': 'D2 snapshot', 'extra': args.extra}
    fixed = D2_FIXED
    try:
        if args.monitor:
            report['monitor'] = check_monitor(read(args.monitor, 32 * 1024 * 1024))
            fixed = report['monitor']['resident']
            report['basis'] = 'linked Monitor'
        if args.main:
            report['main'] = check_main(read(args.main, FILE))
        if args.module:
            report['module'] = check_module(read(args.module, FILE))
            if not args.monitor:
                fixed = SLOT_BASE - BASE + GUARD
                report['basis'] = 'Monitor layout projection (no Monitor ELF)'
        report['levels'] = budgets(fixed, args.extra)
    except (ValueError, OSError) as exc:
        parser.error(str(exc))
    report['fits_policy'] = args.level == 'L0' and report['levels']['L0']['package_free'] >= 0
    print(json.dumps(report, indent=2))
    return 0 if report['fits_policy'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
