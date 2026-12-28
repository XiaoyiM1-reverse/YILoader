"""Decode a Lab2-C RTOS report or the 1024-byte reserved file (read only)."""
import argparse
import hashlib
import json
from pathlib import Path
import struct
import sys

MAGIC, VERSION = 0x3252434C, 1
SECTORS, REF_LBA, LOG_LBA = 15278080, 1619904, 1619905
REF_SHA256 = '406725f78831c5ccd85d41e795aa6474ef57f18fde809bb2c684a94c3c67b32c'
PHASES = {1: 'entry', 2: 'denied', 3: 'borrowed', 4: 'reference_matched',
           5: 'before_write', 6: 'readback_ok', 7: 'restored', 8: 'recovery_unproven'}
STAGES = {0x314e4957:'window', 0x31545348:'probe', 0x31444152:'read', 0x32444152:'read', 0x33444152:'read'}


def decode(data, *, tag=None, kind='auto'):
    if len(data) == 1024:
        if kind == 'post':
            raise ValueError('post report must be 512 bytes')
        if hashlib.sha256(data[:512]).hexdigest() != REF_SHA256:
            raise ValueError('reserved file reference sector has changed')
        kind, data = 'raw', data[512:]
    elif len(data) != 512:
        raise ValueError('expected a 512-byte report or 1024-byte reserved file')
    if data == bytes(512):
        return dict(kind=kind, verdict='empty', passed=False)
    words = struct.unpack('<128I', data)
    magic, version, actual_tag, phase, result, ref, log, sys_b, present, status, signal, enable, rca, flags, post_status = words[:15]
    if magic != MAGIC or version != VERSION or sum(words) & 0xffffffff:
        raise ValueError('invalid magic, version or checksum')
    if not actual_tag or (tag is not None and actual_tag != tag):
        raise ValueError('run tag mismatch')
    if (ref, log) != (REF_LBA, LOG_LBA) or phase not in PHASES:
        raise ValueError('invalid layout or phase')
    if kind == 'raw' and phase != 5:
        raise ValueError('raw log must record the before_write snapshot')
    if kind == 'raw' and (flags & 0xf) != 1:
        raise ValueError('raw snapshot cannot claim post-write progress')
    timer = None
    if words[26] == 0x31524d54:
        if kind == 'raw' or phase not in (1, 2) or flags or words[39] not in (0, 1, 3):
            raise ValueError('invalid timer diagnostic record')
        def sample(i):
            return dict(control=f'0x{words[i]:08x}', count=words[i+1], oem_tick=words[i+2])
        sampled, at_gate = (bool(words[39]&bit) for bit in (1, 2))
        mask = words[37]
        if at_gate and (mask != ((words[34]!=0xb71b0050) | ((words[35]>=12000000)<<1))
                        or result != (0x107 if mask else 0)):
            raise ValueError('timer guard result disagrees with samples')
        timer = dict(before_wait=sample(27) if sampled else None,
                     after_wait=sample(30) if sampled else None,
                     wait_result=words[33] if sampled else None,
                     oem_tick_delta=(words[32]-words[29])&0xffffffff if sampled else None,
                     at_original_guard=sample(34) if at_gate else None,
                     control_mismatch=bool(mask&1) if at_gate else None,
                     count_out_of_range=bool(mask&2) if at_gate else None)
    stage = STAGES.get(words[26])
    matrix = {}
    if words[26] in (0x34435752,0x35435752):
        matrix.update(revision=4,clock_initial=hex(words[17]),clock_active=hex(words[54]),
                      clock_final=hex(words[58]),clock_changed=bool(words[52]),
                      write_prepared=bool(words[55]),write_rc=words[56],readback_rc=words[57],
                      released_sys_b=hex(words[21]),expired=bool(words[59]))
        passed = (kind=='post' and tag is not None and phase==7 and not result and flags==15
                  and words[17] in (0xc0003,0xc0007) and words[54]==0xc0007 and words[58]==words[17]
                  and words[55:58]==(1,0,0) and not words[59] and words[21]==sys_b
                  and words[47:49]==(sys_b|2,sys_b|3) and words[49:52]==(2,0,0))
        if words[26]==0x35435752:
            matrix.update(revision=5,signal_readback=hex(words[60]),enable_readback=hex(words[61]),
                          status_readback=hex(words[62]),missing_enable=hex(words[63]))
            passed = passed and not (words[60]|words[62]|words[63]) and words[61]&0x7f0033==0x7f0033
    elif stage:
        if kind == 'raw' or flags & ~9:
            raise ValueError('invalid matrix record')
        def sample(i):
            return dict(control=f'0x{words[i]:08x}',count=words[i+1],tick=words[i+2])
        mask = words[39]
        delta = (words[42]-words[36])&0xffffffff
        progress = bool(mask&4 and words[40]&0xff==0x13 and delta and words[35]!=words[41])
        matrix = dict(stage=stage, before=sample(27) if stage=='window' and mask&1 else None,
                      held_start=sample(34) if mask&2 else None,
                      held_end_count=words[41], held_tick_delta=delta, polls=words[43],
                      after=sample(44) if mask&8 else None, released_sys_b=f'0x{words[21]:08x}')
        if words[26] in (0x32444152,0x33444152):
            advance = (words[41]-words[35]) % 12000000
            matrix.update(revision=3 if words[26]==0x33444152 else 2, hardware_delta=advance, gate_samples=words[47:49],
                          read_step=words[49], driver_result=words[50], expired=words[51])
            progress = (mask==7 and words[40]&0xff==0x13 and words[34] in (0xb71b0010,0xb71b0050)
                        and max(words[35],words[41])<12000000 and 1200<=advance<48000
                        and 0<words[43]<=20000 and words[47:49]==(sys_b|2,sys_b|3)
                        and words[49:52]==(2,0,0))
        milestone = ((phase,flags)==(2,0) and mask&8 if stage=='window' else
                     (phase,flags)==(7,8 if stage=='probe' else 9) and words[21]==sys_b)
        passed = bool(kind=='post' and tag is not None and progress and not result and milestone)
    else:
        passed = timer is None and kind == 'post' and tag is not None and phase == 7 and not result and (flags & 0xf) == 0xf
    verdict = ('phase_' + stage + ('_pass' if passed else '_incomplete') if stage else
               'timer_diagnostic_only' if timer is not None else
               'post_report_pass' if passed else 'raw_write_evidence' if kind == 'raw'
               else 'host_denied' if phase == 2 else 'recovery_unproven' if phase == 8
               else 'post_report_incomplete_or_tag_unverified')
    return dict(kind=kind, verdict=verdict, passed=passed,
                tag=f'0x{actual_tag:08x}', tag_verified=tag is not None, phase=phase,
                phase_name=PHASES[phase], result=result, reference_lba=ref, log_lba=log,
                sys_b=f'0x{sys_b:08x}', present=f'0x{present:08x}', status=f'0x{status:08x}',
                signal=f'0x{signal:08x}', enable=f'0x{enable:08x}', rca_shifted=f'0x{rca:08x}',
                flags=f'0x{flags:08x}', reference_matched=bool(flags & 1),
                wrote_and_waited=bool(flags & 2), readback_verified=bool(flags & 4),
                restored=bool(flags & 8), post_status=f'0x{post_status:08x}',
                  **({'timer':timer} if timer is not None else {}), **matrix,
                 extra_nonzero={str(i):f'0x{words[i]:08x}' for i in range(15, 127) if words[i]})


def parse_tag(text):
    try:
        value = int(text, 0)
    except ValueError as exc:
        raise argparse.ArgumentTypeError('tag must be a nonzero 32-bit integer') from exc
    if not 0 < value <= 0xffffffff:
        raise argparse.ArgumentTypeError('tag must be a nonzero 32-bit integer')
    return value


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('file', type=Path, help='copied regular file, not a volume or raw disk')
    p.add_argument('--tag', type=parse_tag, help='run tag from package manifest; required to report a pass')
    p.add_argument('--kind', choices=('auto', 'raw', 'post'), default='auto',
                   help='1024-byte input is raw; for 512-byte input select provenance explicitly')
    a = p.parse_args(argv)
    try:
        if not a.file.is_file() or a.file.stat().st_size not in (512, 1024):
            raise ValueError('expected a regular file with size 512 or 1024 bytes')
        result = decode(a.file.read_bytes(), tag=a.tag, kind=a.kind)
    except (OSError, ValueError) as exc:
        print(json.dumps(dict(verdict='invalid', passed=False, error=str(exc))))
        return 2
    print(json.dumps(result, indent=2))
    return 0 if result['passed'] or (result.get('tag_verified') and result.get('timer', {}).get('at_original_guard')) else 1


if __name__ == '__main__':
    sys.exit(main())
