"""Offline MON-01 ARM926 probes; no input binaries or hardware access."""
import json
from pathlib import Path
import struct
import sys

from unicorn import (Uc, UC_ARCH_ARM, UC_MODE_ARM, UC_HOOK_CODE,
                     UC_PROT_READ, UC_PROT_WRITE, UC_PROT_EXEC)
from unicorn.arm_const import (UC_CPU_ARM_926, UC_ARM_REG_R0, UC_ARM_REG_R1,
                               UC_ARM_REG_R2, UC_ARM_REG_R3, UC_ARM_REG_R4,
                               UC_ARM_REG_PC, UC_ARM_REG_SP)

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'p1a'))
import check_p1a as p
from mem_budget import projection

FIRST = p.BASE + 77488
SP = p.UNC + p.END
PAGE = 4096
# stmdb sp!,{r4,lr}; add r4,r0,r1; eor r0,r4,r2; ldmia sp!,{r4,pc}
FUNCTION = struct.pack('<4I', 0xe92d4010, 0xe0804001, 0xe0240002, 0xe8bd8010)
LAST = p.RW - len(FUNCTION)
SITES = (FIRST, ((FIRST + LAST) // 2) & -p.LINE, LAST)


def probe(site):
    lines = p.extended_fetch(site, len(FUNCTION))
    p.need(p.SIZE == 64 * 1024, 'unexpected slot size')
    # Fixed entry: BL site; BX r3. Stop before executing SLOT+8.
    stop = p.SLOT + 8
    entry = struct.pack('<2I', 0xeb000000 | ((site - stop) >> 2), 0xe12fff13)
    cpu = Uc(UC_ARCH_ARM, UC_MODE_ARM)
    cpu.ctl_set_cpu_model(UC_CPU_ARM_926)
    cpu.mem_map(p.SLOT, p.RW - p.SLOT, UC_PROT_READ | UC_PROT_EXEC)
    cpu.mem_map(p.UNC + p.RW, p.END - p.RW, UC_PROT_READ | UC_PROT_WRITE)
    # Adjacent guard pages are read-only, outside the 64 KiB slot.
    cpu.mem_map(p.SLOT - PAGE, PAGE, UC_PROT_READ)
    cpu.mem_map(SP, PAGE, UC_PROT_READ)
    cpu.mem_write(p.LOW, b'\xa6' * p.LINE)
    cpu.mem_write(SP, b'\xa6' * p.LINE)
    cpu.mem_write(p.UNC + p.MID, b'\xa6' * p.LINE)
    cpu.mem_write(p.SLOT, entry)
    cpu.mem_write(site, FUNCTION)

    def snapshot():
        return (cpu.mem_read(p.LOW, p.RW - p.LOW) +
                cpu.mem_read(p.UNC + p.RW, p.HIGH + p.LINE - p.RW))

    a, b, mask, saved = 0xfffffff0, 0x31, 0x5a5aa5a5, 0x12345678
    for reg, value in ((UC_ARM_REG_SP, SP), (UC_ARM_REG_R0, a), (UC_ARM_REG_R1, b),
                       (UC_ARM_REG_R2, mask), (UC_ARM_REG_R3, stop), (UC_ARM_REG_R4, saved)):
        cpu.reg_write(reg, value)
    before = snapshot()
    p.check_guards(before, cpu.reg_read(UC_ARM_REG_SP))
    trace = []
    cpu.hook_add(UC_HOOK_CODE, lambda uc, pc, size, data: trace.append(pc))
    cpu.emu_start(p.SLOT, stop, count=8)
    p.need(trace == [p.SLOT, site, site + 4, site + 8, site + 12, p.SLOT + 4]
           and cpu.reg_read(UC_ARM_REG_PC) == stop, 'unexpected control flow')
    result = cpu.reg_read(UC_ARM_REG_R0)
    p.need(result == (((a + b) & 0xffffffff) ^ mask)
           and cpu.reg_read(UC_ARM_REG_R4) == saved, 'register mismatch')
    after = snapshot()
    p.check_guards(after, cpu.reg_read(UC_ARM_REG_SP))
    # Only the eight bytes pushed to the top of the stack may differ.
    struct.pack_into('<2I', before, p.END - p.LOW - 8, saved, p.SLOT + 4)
    p.need(before == after, 'unexpected memory delta')
    return dict(site=site, lines=lines, trace=trace, r0=result, sp=SP,
                guards_p=[p.LOW, p.MID, p.HIGH], guards_ok=True)


def budget():
    rows = []
    for kib in (64, 96, 256):
        row = projection(kib, 0)
        row.update(end_p=p.BASE + row['package'], old_margin=77488 - row['package'])
        rows.append(row)
    return rows


if __name__ == '__main__':
    print(json.dumps(dict(offline_only=True, hardware_verified=False,
                          probes=[probe(site) for site in SITES], budget=budget()), indent=2))
