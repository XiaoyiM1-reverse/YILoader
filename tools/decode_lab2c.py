"""Decode a Lab2-C report and compare a successful read with an external sector."""
import argparse
import json
from pathlib import Path
import stat
import struct
from typing import NamedTuple

from check_lab2c_layout import CARD_BLOCKS, read_layout


HEADER = struct.Struct('<16I')
EVENT = struct.Struct('<8I')
CAPACITY = 128
SIZE = HEADER.size + CAPACITY * EVENT.size + 512
assert CARD_BLOCKS == (SIZE + 511) // 512
STAGES = ('', 'fence', 'drain', 'isolate', 'configure', 'prepare', 'open', 'read')


class Event(NamedTuple):
    kind: int
    flags: int
    cmd: int
    arg: int
    response: int
    status: int
    samples: int
    outcome: int


def _trace_problem(trace, sectors, lba, version):
    # Mirror sd_poll's event order, including the CMD7 busy wait and ACMD41 retries.
    events = iter(trace)

    def take(kind, flags, cmd, arg):
        e = next(events)
        if e[:4] != (kind, flags, cmd, arg) or e.outcome:
            raise ValueError(f'unexpected or failed event; expected {kind}/{flags}/{cmd}/{arg}')
        if kind == 3:  # WAIT.response contains the raw pre-W1C STATUS.
            if (not e.samples or e.response & 0xffff8080 or
                    (flags and not e.response & flags) or (not flags and e.response & 0x3f)):
                raise ValueError(f'invalid wait status for CMD{cmd}')
        return e

    def command(cmd, flags, arg):
        take(3, 0, 0, 0)
        take(3, 1, cmd, arg)
        if cmd == 7:
            take(3, 2, cmd, arg)
        return take(4, flags, cmd, arg).response

    try:
        for stage in range(1, 5):
            take(0x100, stage, 0, 1 << (stage - 1))
        take(1, 0, 0, sectors)
        command(0, 0, 0)
        if command(8, 0x1a, 0x1aa) & 0xfff != 0x1aa:
            return 'invalid CMD8 echo'
        while True:
            if command(55, 0x1a, 0) & 0xfff9e028 != 0x20:
                return 'invalid CMD55 response'
            ocr = command(41, 2, 0x40ff8000)
            if ocr & 0x80000000:
                break
        if not (ocr & 0x40000000 and ocr & 0xff8000):
            return 'card not ready for block addressing'
        command(2, 9, 0)
        r6 = command(3, 0x1a, 0)
        rca = r6 & 0xffff0000
        if not rca or r6 & 0xe000:
            return 'invalid CMD3 response'
        if version == 2:
            command(9, 9, rca)
            csd = take(6, 0, 9, rca)
            if ((csd.status >> 22) & 3) != 1 or ((((csd.response >> 8) & 0x3fffff) + 1) << 10) != sectors:
                return 'CSD capacity does not match plan'
        if command(7, 0x1b, rca) & 0xfff9e008:
            return 'card selection failed'
        if command(13, 0x1a, rca) & 0xfff9ff08 != 0x900:
            return 'card not in TRAN state'
        take(2, 0, 0, lba)
        if command(17, 0x3a, lba) & 0xfff9e008:
            return 'invalid CMD17 response'
        take(3, 32, 17, lba)
        take(5, 512, 17, lba)
        take(3, 2, 17, lba)
        if next(events, None) is not None:
            return 'extra events after CMD17 transfer'
    except StopIteration:
        return 'incomplete trace'
    except ValueError as exc:
        return str(exc)
    return None


def decode(raw, reference=None, expected_lba=None):
    """Structural errors raise ValueError. Failed transport still returns raw data."""
    if len(raw) != SIZE:
        raise ValueError(f'expected {SIZE} bytes')
    h = HEADER.unpack_from(raw)
    if h[0] != 0x3143324c or h[1] not in (1, 2) or h[2] != SIZE:
        raise ValueError('invalid L2C1 header')
    if sum(struct.unpack(f'<{SIZE // 4}I', raw)) & 0xffffffff:
        raise ValueError('bad report checksum')
    stage, result, lba, sectors, count, dropped = h[3:9]
    if not 1 <= stage < len(STAGES) or count > CAPACITY or h[14] not in (0, 512):
        raise ValueError('invalid stage, trace length or raw byte count')
    if reference is not None and len(reference) != 512:
        raise ValueError('reference must be exactly 512 bytes')
    trace = [Event(*EVENT.unpack_from(raw, HEADER.size + i * EVENT.size)) for i in range(count)]
    sector = bytes(raw[-512:])
    d = dict(version=h[1], stage=stage, stage_name=STAGES[stage], result=result, lba=lba, sectors=sectors,
             trace_count=count, trace_dropped=dropped, trace=trace, raw=sector, raw_bytes=h[14],
             diag=dict(zip(('samples', 'dma', 'clock', 'expected_div', 'planned_hz'), h[9:14])),
             differences=None, first_diff=None, passed=False)
    if stage != 7 or result or h[14] != 512:
        problem = 'incomplete or failed read'
    elif dropped:
        problem = 'trace overflow'
    elif lba >= sectors:
        problem = 'LBA outside card'
    else:
        problem = _trace_problem(trace, sectors, lba, h[1])
        if not problem:
            if expected_lba is None or expected_lba != lba:
                problem = 'expected LBA missing or different'
            elif reference is None:
                problem = 'independent reference required'
            else:
                diff = [i for i, (a, b) in enumerate(zip(sector, reference)) if a != b]
                d.update(differences=len(diff), first_diff=diff[0] if diff else 512, passed=not diff)
                problem = 'sector mismatch' if diff else 'match'
    d['reason'] = problem
    return d


def reference_sector(image, lba):
    """Read one absolute 512-byte block from a regular, whole-card image."""
    if not 0 <= lba <= 0xffffffff:
        raise ValueError('LBA must be in the unsigned 32-bit range')
    if not stat.S_ISREG(image.stat().st_mode):
        raise ValueError('reference image must be a regular file')
    with image.open('rb') as src:
        size = src.seek(0, 2)
        if size % 512:
            raise ValueError('reference image size must be a multiple of 512 bytes')
        if lba >= size // 512:
            raise ValueError('LBA outside reference image')
        src.seek(lba * 512)
        sector = src.read(512)
    if len(sector) != 512:
        raise ValueError('short read from reference image')
    return sector


def read_report(source, offset=None, *, card_lba=None):
    """Read a standalone report or a report at a known offset in a raw dump."""
    if not stat.S_ISREG(source.stat().st_mode):
        raise ValueError('report source must be a regular file')
    if offset is not None and (not 0 <= offset <= 0xffffffff or offset % 4):
        raise ValueError('dump offset must be a word-aligned unsigned 32-bit byte offset')
    if card_lba is not None and (offset is not None or not 0 < card_lba <= 0xffffffff):
        raise ValueError('card report requires an exclusive, nonzero unsigned 32-bit LBA')
    with source.open('rb') as src:
        if card_lba is not None:
            size = src.seek(0, 2)
            if size % 512 or card_lba + CARD_BLOCKS > size // 512:
                raise ValueError('report extent outside raw whole-card image')
            src.seek(card_lba * 512)
            extent = src.read(CARD_BLOCKS * 512)
            if len(extent) != CARD_BLOCKS * 512 or any(extent[SIZE:]):
                raise ValueError('report extent truncated or padding damaged')
            raw = extent[:SIZE]
        elif offset is None:
            raw = src.read(SIZE + 1)
        else:
            if offset + SIZE > src.seek(0, 2):
                raise ValueError('report window exceeds dump size')
            src.seek(offset)
            raw = src.read(SIZE)
    if len(raw) != SIZE:
        raise ValueError(f'expected {SIZE} bytes in report window')
    return raw


def audit_card(before, after, report_lba, sectors):
    """Compare all bytes outside a zero-initialized report extent, read-only."""
    if not 0 < report_lba or report_lba + CARD_BLOCKS > sectors:
        raise ValueError('report extent outside expected card geometry')
    if any(not stat.S_ISREG(p.stat().st_mode) for p in (before, after)) or before.samefile(after):
        raise ValueError('audit requires two distinct regular image files')
    start, end = report_lba * 512, (report_lba + CARD_BLOCKS) * 512
    size = sectors * 512
    with before.open('rb') as old, after.open('rb') as new:
        if old.seek(0, 2) != size or new.seek(0, 2) != size:
            raise ValueError('image lengths do not match the reported card geometry')
        old.seek(start)
        baseline = old.read(end - start)
        if len(baseline) != end - start or any(baseline):
            raise ValueError('baseline report extent must be fully zeroed')
        for lo, hi in ((0, start), (end, size)):
            old.seek(lo)
            new.seek(lo)
            while lo < hi:
                count = min(1024 * 1024, hi - lo)
                a, b = old.read(count), new.read(count)
                if len(a) != count or len(b) != count:
                    raise ValueError('short read during card audit')
                if a != b:
                    return lo + next(i for i, pair in enumerate(zip(a, b)) if pair[0] != pair[1])
                lo += count
    return None


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('report', type=Path)
    locations = p.add_mutually_exclusive_group()
    locations.add_argument('--dump-offset', type=lambda s: int(s, 0),
                   help='known report byte offset from the start of an external raw RAM dump')
    locations.add_argument('--report-lba', type=lambda s: int(s, 0),
                           help='start of the reserved report extent in a post-run raw card image')
    refs = p.add_mutually_exclusive_group()
    refs.add_argument('--reference', type=Path, help='independent 512-byte sector file')
    refs.add_argument('--reference-image', type=Path, help='independent raw whole-card image starting at LBA 0')
    p.add_argument('--lba', type=lambda s: int(s, 0), help='expected absolute LBA')
    p.add_argument('--audit-card', action='store_true',
                   help='verify baseline layout and require unchanged bytes outside the report extent')
    p.add_argument('--verbose', action='store_true', help='include trace and raw bytes in JSON')
    args = p.parse_args(argv)
    if args.audit_card and (args.report_lba is None or args.reference_image is None):
        p.error('--audit-card requires --report-lba and a pre-run --reference-image')
    if args.reference_image is not None and args.lba is None:
        p.error('--reference-image requires an independently specified --lba')
    if args.report_lba is not None:
        if args.lba is None or not 0 <= args.lba <= 0xffffffff or not (args.reference or args.reference_image):
            p.error('--report-lba requires an independent reference and an explicit valid --lba')
        if args.report_lba <= args.lba < args.report_lba + CARD_BLOCKS:
            p.error('source LBA overlaps the report extent')
    try:
        layout = None
        report = read_report(args.report, args.dump_offset, card_lba=args.report_lba)
        if args.reference_image is not None:
            if args.report.samefile(args.reference_image):
                raise ValueError('report and reference image must be separate files')
            if args.audit_card:
                layout, reference = read_layout(args.reference_image, args.lba, args.report_lba)
            else:
                reference = reference_sector(args.reference_image, args.lba)
        else:
            if args.reference is not None and args.report.samefile(args.reference):
                raise ValueError('report source and reference sector must be separate files')
            reference = args.reference.read_bytes() if args.reference else None
        d = decode(report, reference, args.lba)
        if args.report_lba is not None and d['version'] != 2:
            raise ValueError('card report needs version 2 with CMD9 capacity evidence')
        if args.audit_card:
            if d['sectors'] != layout['sectors']:
                raise ValueError('reported card geometry differs from baseline layout')
            first = audit_card(args.reference_image, args.report, args.report_lba, layout['sectors'])
            d['card_audit'] = dict(layout=layout, outside_extent_unchanged=first is None,
                                   first_changed_byte=first, first_changed_lba=None if first is None else first // 512)
            if first is not None:
                d['passed'] = False
                d['reason'] = 'card modified outside report extent'
    except (OSError, ValueError) as exc:
        p.error(str(exc))
    if args.verbose:
        d['raw'] = d['raw'].hex()
        d['trace'] = [e._asdict() for e in d['trace']]
    else:
        del d['trace'], d['raw']
    print(json.dumps(d, indent=2))
    return 0 if d['passed'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
