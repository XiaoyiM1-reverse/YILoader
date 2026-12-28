"""Build a card-bound Lab2-C 3.2-f2 RTOS package from a regular reference file."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import secrets
import struct
from zipfile import ZipFile, ZipInfo

import build_lab as lab
from project_paths import SDK_ROOT
from tools.decode_lab2c_rtos import LOG_LBA, REF_LBA, REF_SHA256, SECTORS, parse_tag

ROOT = lab.b.ROOT


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('reference', type=Path, help='verified 512-byte reference copy, not a device')
    p.add_argument('--tag', type=parse_tag, help='explicit nonzero run tag; otherwise random')
    mode = p.add_mutually_exclusive_group()
    mode.add_argument('--timer-diag', action='store_true', help='sample timer and exit before opening the SD window')
    mode.add_argument('--stage', choices=('window','probe','read','rw4','rw5'), help='sequential real-camera matrix stage')
    p.add_argument('--zip', action='store_true', help='also archive the direct module and tools')
    a = p.parse_args(argv)
    if not a.reference.is_file() or a.reference.stat().st_size != 512:
        p.error('reference must be a 512-byte regular file')
    ref = a.reference.read_bytes()
    if len(ref) != 512 or hashlib.sha256(ref).hexdigest() != REF_SHA256:
        p.error('reference does not match the verified test card')
    tag = a.tag if a.tag is not None else secrets.randbelow(0xffffffff) + 1
    manual = ROOT / ('docs/LAB2C-READ3.md' if a.stage=='read' else 'docs/LAB2C-MATRIX.md' if a.stage else 'docs/LAB2C-TIMER.md' if a.timer_diag else 'docs/LAB2C-RTOS.md')
    if a.stage=='rw4': manual = ROOT/'docs/LAB2C-RW4.md'
    if a.stage=='rw5': manual = ROOT/'docs/LAB2C-RW5.md'
    if not manual.is_file():
        p.error('missing docs/LAB2C-RTOS.md')
    base = ROOT / 'out/lab2c_rtos'
    base.mkdir(parents=True, exist_ok=True)
    lab.out = base / f'{tag:08x}'
    try:
        lab.out.mkdir()
    except FileExistsError:
        p.error(f'output for tag 0x{tag:08x} already exists; choose a new tag')
    for key in ('TEMP', 'TMP', 'TMPDIR'):
        os.environ[key] = str(lab.out)
    (lab.out / 'lab2c_rtos_binding.h').write_text(
        '#include <stdint.h>\n'
        f'#define LC_REF_LBA {REF_LBA}u\n#define LC_LOG_LBA {LOG_LBA}u\n'
        f'#define LC_SECTORS {SECTORS}u\n#define LC_RUN_TAG 0x{tag:08x}u\n'
        'static const uint8_t lc_reference[512] = {' + ','.join(map(str, ref)) + '};\n',
        encoding='ascii')
    src = ROOT / 'src'
    sdk_sd = SDK_ROOT / 'bsp/sd'
    b = lab.b
    no_sd = a.timer_diag or a.stage in ('window','probe')
    sd_sources = [] if no_sd else [sdk_sd / 'src/sd_poll.c']
    define = ['-DLC_' + (a.stage.upper() if a.stage else 'TIMER_DIAG')] if a.stage or a.timer_diag else []
    if a.stage=='rw5': define.append('-DLC_RW4')
    body, sym = lab.build('lab2c_rtos', [src / 'boot02_entry.S', src / 'lab2c_rtos.c', *sd_sources],
        ['-I' + str(lab.out), '-I' + str(SDK_ROOT/'bsp/include'), '-I' + str(sdk_sd/'include'),
          '-T', str(b.LINKER_SCRIPT), '-fno-tree-loop-distribute-patterns',
          *(['-ffunction-sections', '-Wl,--gc-sections'] if a.stage in ('read','rw4','rw5') else []), *define],
         allow_system_instructions=True)
    size = len(body) + 32
    if not (body and size % 4 == 0 and size <= min(77488, b.PLUSMAX)
            and sym['_start'] == b.ENTRY and sym['__image_end'] == b.BASE + size
            and b.ENTRY <= sym['yl_entry'] < sym['__image_end'] <= b.SAFE_BODY_END + 1
            and body.count(ref) == (0 if no_sd else 1)):
        raise ValueError('unexpected image layout or number of embedded references')
    words = [b.MAGIC, b.VERSION, size, b.CACHED_BASE, b.CACHED_ENTRY, 0, b.FOR_F2, 0]
    words[5] = (-sum(words) - sum(struct.unpack(f'<{len(body)//4}I', body))) & 0xffffffff
    image = struct.pack('<8I', *words) + body
    digest = hashlib.sha256(image).hexdigest()
    manifest = dict(firmware='3.2-f2', tag=f'0x{tag:08x}', sector_count=SECTORS,
                    reference_lba=REF_LBA, log_lba=LOG_LBA, reference_sha256=REF_SHA256,
                    image_bytes=size, image_sha256=digest)
    manifest['mode'] = a.stage or ('timer-diagnostic' if a.timer_diag else 'sd-read-write')
    (lab.out / 'M1PLUS.BIN').write_bytes(image)
    label = a.stage.upper() if a.stage else 'TIMER' if a.timer_diag else 'RTOS'
    if a.stage=='rw4': manifest['revision']=4
    if a.stage=='rw5': manifest['revision']=5
    if a.stage == 'read':
        label = 'READ3'
        manifest['revision'] = 3
    (lab.out/'MANIFEST.json').write_text(json.dumps(manifest, indent=2)+'\n',encoding='utf8')
    if not a.zip:
        print(json.dumps(manifest, indent=2))
        print(lab.out / 'M1PLUS.BIN')
        return
    package = base / f'YILoader-Lab2C-{label}-3.2-f2-{digest[:12]}.zip'
    with ZipFile(package, 'x') as z:
        for name, data in (
            ('M1PLUS.BIN', image), ('MANIFEST.json', (json.dumps(manifest, indent=2) + '\n').encode()),
            (manual.name, manual.read_bytes()),
            ('decode_lab2c_rtos.py', (ROOT/'tools/decode_lab2c_rtos.py').read_bytes()),
        ):
            z.writestr(ZipInfo(name), data)
    with ZipFile(package) as z:
        if z.testzip() or z.read('M1PLUS.BIN') != image:
            raise ValueError('ZIP integrity check failed')
    print(json.dumps(manifest, indent=2))
    print(package)


if __name__ == '__main__':
    main()
