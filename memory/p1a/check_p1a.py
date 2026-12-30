"""MON-01 hosted ELF pair: offline accounting only. Python 3.8+, stdlib."""
import argparse
import json
import struct
from pathlib import Path

BASE, ENTRY, SLOT, RW = 0x015DA000, 0x015DA020, 0x015E4000, 0x015EE000
LINE, STACK, SIZE = 32, 8192, 65536
UNC, CACHE = 0x40000000, 0xC0000000
END = SLOT + SIZE
LOW, MID, HIGH = SLOT - LINE, END - STACK - LINE, END
F2_END = 0x015FF000  # cdc_physical/loader.ld assertion, not a silicon limit
ELF_MAX = 32 << 20
STATE_SIZE = STACK + 128 * 4 + 4


def need(condition, reason):
    if not condition:
        raise ValueError(reason)


def physical(va, n):
    for base, limit in ((0, 0x10000000), (UNC, 0x60000000), (CACHE, 0xE0000000)):
        if base <= va < limit and 0 < n <= limit - va:
            return va - base
    raise ValueError('bad or crossing alias window')


def project(level):
    size = {'L1R': SIZE, 'L1X': SIZE, 'L2': 4 * SIZE}[level]
    end = SLOT + size + LINE
    return dict(level=level, slot=size, package=end - BASE, end_p=end,
                linker_margin=F2_END - end, stack_guard_p=end - STACK - 2 * LINE,
                duration_s=[60, 300] if level == 'L1R' else None,
                pages_4k=size // 4096,
                execution_proven=False, ownership_proven=False)


def loads(blob, host):
    count = 3 if host else 2
    need(52 <= len(blob) <= ELF_MAX, 'ELF size')
    ident, typ, cpu, ver, entry, ph, _, flags, eh, ps, num = struct.unpack_from(
        '<16sHHIIIIIHHH', blob)
    need(ident[:9] == b'\x7fELF\1\1\1\0\0' and flags in (0x5000000, 0x5000200)
         and (typ, cpu, ver, eh, ps, num) == (2, 40, 1, 52, 32, count), 'ELF header')
    cursor = ph + num * ps
    need(entry == (ENTRY if host else SLOT) and ph >= eh and ph % 4 == 0
         and cursor <= len(blob), 'entry or PHDR bounds')
    result = []
    for i in range(num):
        kind, off, va, pa, f, n, perm, a = struct.unpack_from('<8I', blob, ph + i * ps)
        need(kind == 1 and cursor <= off <= len(blob) - f and f <= n, 'LOAD backing')
        cursor = off + f
        need(a and not a & (a - 1) and (va - off) % a == 0, 'p_align')
        p = physical(va, n)
        need(physical(pa, n) == p and pa == (p if host else va), 'LMA')
        need(p % LINE == 0 and va == p + (UNC if i else 0), 'view or line alignment')
        need(not result or p >= result[-1]['end'], 'physical overlap or order')
        need(perm in (((5, 7), (6,), (4, 6))[i] if host else ((5,), (6,))[i]), 'flags')
        need(i or (va == entry and f >= 4), 'entry backing')
        result.append(dict(start=p, end=p+n, offset=off, files=f, zero=n-f, flags=perm))
    return result


def host_stack(blob, text):
    # Unstripped ELF32: state starts with the private stack, inside .yldata.
    sh = struct.unpack_from('<I', blob, 32)[0]
    step, count = struct.unpack_from('<HH', blob, 46)
    need(step == 40 and 0 < count <= 1024 and sh + step*count <= len(blob), 'section table')
    sections = [struct.unpack_from('<10I', blob, sh + i*step) for i in range(count)]
    matches = []
    for s in sections:
        if s[1] != 2:
            continue
        off, length, link = s[4:7]
        need(link < count and length % 16 == 0 and s[9] == 16 and length <= 1 << 20
             and off + length <= len(blob), 'symtab bounds')
        table = sections[link]
        start, size = table[4:6]
        need(table[1] == 3 and start + size <= len(blob), 'strtab bounds')
        for pos in range(off, off+length, 16):
            name, addr, n, info, _, idx = struct.unpack_from('<IIIBBH', blob, pos)
            if name + 6 <= size and blob[start+name:start+name+6] == b'state\0':
                need(0 < idx < count and info & 15 == 1, 'state symbol')
                sec = sections[idx]
                need(sec[1] == 1 and sec[3] <= addr and addr+n <= sec[3]+sec[5]
                     and sec[4]-sec[3] == text['offset']-text['start']
                     and text['start']+4 <= addr and addr+n <= text['end']
                     and addr % LINE == 0 and n == STATE_SIZE, 'state stack range')
                matches.append(UNC + addr)
    need(len(matches) == 1, 'expected one state object; use unstripped loader')
    return matches[0]


def check_loader(blob):
    text, data, slot = loads(blob, True)
    need(text['end'] == data['start'] and data['end'] <= LOW and data['end'] % LINE == 0
         and all(not s['zero'] for s in (text, data, slot)), 'host backing or extent')
    need((slot['start'], slot['end']) == (LOW, HIGH+LINE)
         and not any(blob[slot['offset']:slot['offset']+slot['files']]), 'slot backing')
    stack = host_stack(blob, text)
    return dict(file=len(blob), package=HIGH+LINE-BASE, host_free=LOW-data['end'],
                host_stack=[stack, stack+STACK], loads=[text, data, slot],
                host_rwx=text['flags'] == 7)


def check_guards(ram, sp):
    need(len(ram) == SIZE + 2*LINE and sp == UNC+END, 'reservation size or stack pointer')
    for p in (LOW, MID, HIGH):
        need(ram[p-LOW:p-LOW+LINE] == b'\xa6'*LINE, f'guard {p:#x}')


def check_module(blob):
    rx, rw = loads(blob, False)
    need(not rx['zero'] and rw['start'] == RW and rw['end'] <= MID, 'RX tail, RW or stack guard')
    ram = bytearray(b'\xa6' * (SIZE + 2*LINE))
    for seg in (rx, rw):
        dst, off, f = seg['start']-LOW, seg['offset'], seg['files']
        ram[dst:dst+f] = blob[off:off+f]
        ram[dst+f:seg['end']-LOW] = bytes(seg['zero'])
    check_guards(ram, UNC+END)
    return dict(file=len(blob), fits_old_file_cap=len(blob) <= SIZE,
                rx_free=RW-rx['end'], rw_free=MID-rw['end'],
                guest_stack=[UNC+END-STACK, UNC+END], guards_p=[LOW, MID, HIGH],
                loads=[rx, rw])


def cache_trace(rx_size):
    need(4 <= rx_size <= RW-SLOT, 'RX span')
    return [['copy_zero_4'], ['verify_guards_io'], ['drain'],
            ['drop', CACHE+SLOT, CACHE+END-1], ['drop', SLOT, END-1], ['flush_i'],
            ['compare', SLOT, UNC+SLOT, rx_size], ['invoke', SLOT, UNC+END], ['guards_after']]


def verify_trace(trace, rx_size):
    expected = cache_trace(rx_size)
    need(trace == expected, 'unexpected MON-01 cache/return sequence')


def residency(samples):
    """L1R standalone data-only projection: (elapsed seconds, 4K-page pass mask)."""
    need(2 <= len(samples) <= 301, 'sample count')
    previous = -1
    for sample in samples:
        need(isinstance(sample, (tuple, list)) and len(sample) == 2, 'sample format')
        t, mask = sample
        need(type(t) is int and previous < t <= 300 and mask == 0xffff, 'time or page fault')
        previous = t
    need(samples[0][0] == 0 and previous >= 60, 'L1R duration')
    return previous


def extended_fetch(va, size):
    """Hypothetical L1X instruction range beyond the historical package line."""
    need(va >= BASE + 77488 and va % 4 == 0 and size >= 4 and size % 4 == 0
         and va + size <= RW, 'outside extended low ARM text')
    return [va & -LINE, (va + size + LINE - 1) & -LINE]


def read(path, limit):
    with path.open('rb') as stream:
        return stream.read(limit+1)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--loader', type=Path)
    parser.add_argument('--module', type=Path)
    parser.add_argument('--trace', type=Path)
    args = parser.parse_args()
    report = dict(offline_only=True, projections=[project(k) for k in ('L1R', 'L1X', 'L2')])
    try:
        need(not args.trace or args.module, '--trace requires --module')
        if args.loader:
            report['loader'] = check_loader(read(args.loader, ELF_MAX))
        if args.module:
            module = report['module'] = check_module(read(args.module, ELF_MAX))
            rx_size = module['loads'][0]['end'] - SLOT
            report['expected_trace'] = cache_trace(rx_size)
            if args.trace:
                raw = read(args.trace, 4096)
                need(len(raw) <= 4096, 'oversize trace')
                verify_trace(json.loads(raw), rx_size)
                report['trace_matched'] = True
    except (ValueError, OSError, RecursionError) as error:
        parser.error(str(error))
    print(json.dumps(report, indent=2))


if __name__ == '__main__':
    main()
