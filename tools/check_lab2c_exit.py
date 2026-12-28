"""ARM simulation of real Lab2-C card-task exits; no physical device access."""
import os
from pathlib import Path
import struct
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import build_lab as lab
from project_paths import SDK_ROOT
from arm_model import Emu, STACK, UC_HOOK_CODE, UC_ARM_REG_CPSR

HOST, SYS, DMA, SRC = 0x21a00000, 0x300a3000, 0x300a900c, 0x30000a30
ENTRY = 0x015da020
OEM_EXIT, OEM_POST, OEM_WAIT = 0x32a0, 0x26c8c, 0x1967ec


def build(diag):
    lab.out = ROOT/'out/lab2c_exit_model'
    lab.out.mkdir(parents=True, exist_ok=True)
    for key in ('TEMP', 'TMP', 'TMPDIR'):
        os.environ[key] = str(lab.out)
    (lab.out/'lab2c_card_binding.h').write_text(
        '#define LC_BIND_SECTORS 8192u\n#define LC_BIND_SOURCE_LBA 1234u\n'
        '#define LC_BIND_REPORT_LBA 1300u\n#define LC_BIND_REPORT_BLOCKS 10u\n'
        'static const uint8_t lc_bound_reference[512] = { 1 };\n'
        '#define LC_DIAG_TAG 0x78563412u\n', encoding='ascii')
    src = ROOT/'src'
    return lab.build('exit_diag' if diag else 'exit_model', [src/name for name in (
        'boot02_entry.S', 'lab2c_card_entry.c', 'lab2c_f2_backend.c', 'lab2c_flow.c',
        'lab2c_handoff.c', 'lab2c_f2_volume.c', 'lab2c_f2_timer.c',
    )] + [SDK_ROOT/'bsp/sd/src'/name for name in ('m1_sd.c', 'sd_poll.c')],
        ['-I'+str(lab.out), '-I'+str(SDK_ROOT/'bsp/include'),
         '-I'+str(SDK_ROOT/'bsp/sd/include'), '-T', str(lab.b.LINKER_SCRIPT),
         *(['-DLC_DIAG'] if diag else [])],
        allow_system_instructions=True)


def run(body, sym, case, expected, diag):
    emu = Emu()
    emu.load(ENTRY, body)
    emu.load(ENTRY+0x40000000, body)
    if diag:
        emu.load(0x415ec800, bytes(56))
    for addr in (OEM_EXIT, OEM_POST, OEM_WAIT):
        emu.load(addr, bytes(4))
    # Stub successful asynchronous worker marker delivery, not the exit logic.
    slot = sym['lc_card_slot'] + 0x40000000
    emu.w32(slot+4096+4672+512+4, 1)
    emu.r[13] = STACK-0x20
    words = struct.unpack(f'<{len(body)//4}I', body)
    wfi = {ENTRY+4*i for i, w in enumerate(words) if
           sym['lc_f2_finish'] <= ENTRY+4*i < sym['lc_card_slot'] and
           (w & 0xffff0fff) == 0xee070f90}
    assert wfi
    sys = [0x19003208 if case == 'partial_window' else 0x1900320b]
    dma_reads, waits, posts, writes, exits = [], [], [], [], []

    def mask():
        return emu.cpu.reg_read(UC_ARM_REG_CPSR) & 0xff

    def hook(cpu, addr, size, _):
        if addr == OEM_EXIT or addr in wfi:
            exits.append(('oem' if addr == OEM_EXIT else 'wfi', mask()))
            cpu.emu_stop()
        elif addr in (OEM_POST, OEM_WAIT):
            (posts if addr == OEM_POST else waits).append(mask())
            emu.r[0] = 0
            emu.pc = emu.r[14]

    def read(a, n):
        assert n == 4, (hex(a), n)
        if a == DMA:
            dma_reads.append(mask())
            if (case == 'fence_timeout' or case == 'late_drain' and len(dma_reads) == 3
                    or case == 'late_isolate' and len(dma_reads) == 4):
                return 0
            return 1
        if a == SYS:
            return sys[0]
        if a == HOST+0x24:
            return 0x130000
        if a == HOST+0x30:
            return 0
        if a == HOST+0x40:
            return 0 if case == 'configure_clean' else 0x01000000
        if a == SRC:
            return 0xf0
        if a == HOST+0x2c:
            return 1<<24  # Hold reset request until the iteration limit.
        raise AssertionError(hex(a))

    def write(a, n, v, pc):
        assert n == 4 and mask() == 0xd3, (hex(a), n, mask())
        writes.append((a, v))
        # For the partial-window case, ignore the write to model bad readback.

    emu.io_read, emu.log_w = read, write
    for addr in (OEM_EXIT, OEM_POST, OEM_WAIT, *wfi):
        emu.cpu.hook_add(UC_HOOK_CODE, hook, begin=addr, end=addr)
    emu.cpu.emu_start(sym['card_task'], 0x41610000, count=6000000)
    _, _, _, stage, result = struct.unpack('<5I', emu.read_bytes(slot+4096, 20))
    outcome, byte, expected_stage, expected_writes = expected
    assert exits == [(outcome, byte)], (case, exits, hex(emu.pc))
    assert stage == expected_stage and result, (case, stage, result)
    assert [a for a, v in writes] == expected_writes, (case, writes)
    assert all(a != HOST+0x0c for a, _ in writes), (case, writes)
    expected_posts = [0x13, 0x13] if diag and outcome == 'oem' else [0x13]
    assert posts == expected_posts and all(m == 0x13 for m in waits), (case, posts, waits)
    if case != 'fence_timeout':
        assert 0xd3 in dma_reads and not waits, (case, dma_reads, waits)
    else:
        assert len(waits) == 49 and dma_reads == [0x13]*50, (waits, dma_reads)
    print(f'{"diag" if diag else "base"}/{case}: stage={stage} result={result:#x} '
          f'exit={outcome} CPSR.low={byte:#x} writes={writes}')


if __name__ == '__main__':
    cases = {
        'fence_timeout': ('oem', 0x13, 1, []),
        'late_drain': ('oem', 0x13, 2, []),
        'late_isolate': ('oem', 0x13, 3, []),
        'configure_clean': ('oem', 0x13, 4, []),
        'partial_window': ('wfi', 0xd3, 4, [SYS]),
        'post_reset_failure': ('wfi', 0xd3, 4, [HOST+0x38, HOST+0x2c]),
    }
    for diag in (False, True):
        body, sym = build(diag)
        assert len(body)+32 <= 77488 and sym['__image_end'] <= 0x015ec800
        for case, expected in cases.items():
            run(body, sym, case, expected, diag)
