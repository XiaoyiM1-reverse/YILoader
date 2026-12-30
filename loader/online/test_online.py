"""ARM926 / Unicorn, injected volatile SD. No card, USB or hardware access."""
from hashlib import sha256
from pathlib import Path
import struct
import subprocess
import tempfile

from unicorn import Uc, UC_ARCH_ARM, UC_MODE_ARM
from unicorn.arm_const import UC_ARM_REG_SP, UC_ARM_REG_LR, UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_PC

HERE = Path(__file__).resolve().parent
BASE, STOP, DATA = 0x100000, 0x110000, 0x120000
SHIM = r'''
#include "yl_online.h"
static uint8_t bank[2][4096];
static uint32_t fault, live, count[2], opened;
static int start(void *c, uint32_t size) {
    if (opened || size > 4096) return 1;
    opened = 1;
    count[!live] = size;
    return fault == 1;
}
static int put(void *c, uint32_t off, const uint8_t *src, uint32_t n) {
    if (!opened || fault == 2) return 1;
    for (unsigned i=0; i<n; ++i) bank[!live][off+i] = src[i];
    return 0;
}
static int get(void *c, int stage, uint32_t off, uint8_t *dst, uint32_t n, uint32_t *got) {
    unsigned idx = live ^ stage;
    if (off > count[idx] || (stage && !opened)) return 1;
    if (n > count[idx]-off) n = count[idx]-off;
    for (unsigned i=0; i<n; ++i) dst[i] = bank[idx][off+i];
    if (stage && fault == 3 && n) --n;
    if (stage && fault == 4 && n) dst[0] ^= 1;
    *got = n;
    return 0;
}
static int publish(void *c) {
    if (!opened || fault == 5) return 1;
    live ^= 1;
    opened = 0;
    return 0;
}
static void discard(void *c) { opened = 0; }
int run(unsigned type, unsigned n) {
    static const yl_sd_ops ops = {0, start, put, get, publish, discard};
    if (type == 1) { yl_set_sd(&ops); fault = n; return opened; }
    if (type == 2) { yl_disconnect(); return opened; }
    return yl_request(type, (uint8_t *)0x120000, n, (uint8_t *)0x120100, (size_t *)0x120200);
}
'''


def build(tmp):
    (tmp/'shim.c').write_text(SHIM, encoding='ascii')
    flags = ['arm-none-eabi-gcc', '-mcpu=arm926ej-s', '-Os', '-ffreestanding', '-Wall', '-Werror']
    subprocess.run(flags + ['-Wextra', '-fanalyzer', '-c', HERE/'yl_online.c'], cwd=tmp, check=True)
    subprocess.run(['arm-none-eabi-size', 'yl_online.o'], cwd=tmp, check=True)
    subprocess.run(flags + ['-nostdlib', '-Wl,-Ttext=0x100000,-e,run', '-I', HERE,
                            'shim.c', 'yl_online.o', '-o', 'run.elf'], cwd=tmp, check=True)
    subprocess.run(['arm-none-eabi-objcopy', '-O', 'binary', 'run.elf', 'run.bin'], cwd=tmp, check=True)
    cpu = Uc(UC_ARCH_ARM, UC_MODE_ARM)
    cpu.mem_map(BASE, 0x21000)
    cpu.mem_write(BASE, (tmp/'run.bin').read_bytes())
    return cpu, struct.unpack_from('<I', (tmp/'run.elf').read_bytes(), 24)[0]


def test_online():
    with tempfile.TemporaryDirectory() as tmp:
        cpu, entry = build(Path(tmp))

    def req(op, payload=b'', rc=0):
        cpu.mem_write(DATA, payload)
        cpu.mem_write(DATA+512, b'\xff'*4)
        cpu.reg_write(UC_ARM_REG_SP, DATA)
        cpu.reg_write(UC_ARM_REG_LR, STOP)
        cpu.reg_write(UC_ARM_REG_R0, op)
        cpu.reg_write(UC_ARM_REG_R1, len(payload))
        cpu.emu_start(entry, STOP, count=5000000)
        assert cpu.reg_read(UC_ARM_REG_PC) == STOP
        assert cpu.reg_read(UC_ARM_REG_R0) == rc, (op, rc, cpu.reg_read(UC_ARM_REG_R0))
        if op < 0x20:
            return
        n, = struct.unpack('<I', cpu.mem_read(DATA+512, 4))
        assert n <= 124 and (not rc or not n)
        return bytes(cpu.mem_read(DATA+256, n))

    def begin(dest, data, rc=0):
        req(0x21, struct.pack('<BI32s', dest, len(data), sha256(data).digest()), rc)

    def send(data):
        for i in range(0, len(data), 124):
            req(0x22, struct.pack('<I', i) + data[i:i+124])

    def verify(dest, data):
        for i in range(0, len(data), 124):
            assert req(0x24, struct.pack('<BI', dest, i)) == data[i:i+124]
        assert req(0x24, struct.pack('<BI', dest, len(data))) == b''

    begin(1, b'x', 6)
    begin(0, b'', 3)
    begin(0, bytes(4097), 3)
    begin(2, b'x', 1)
    req(0x24, bytes(5), 2)
    req(1)
    for dest in (0, 1):
        for size in (55, 56, 64, 124, 4096):
            old = bytes((i % 251 for i in range(size)))
            begin(dest, old)
            send(old)
            req(0x23)
            verify(dest, old)
        for op in (2, 0x20, 0x25, 0x23):
            begin(dest, b'abc')
            begin(dest, b'abc', 2)
            req(0x22, b'\xff'*4+b'x', 3)
            req(0x22, bytes(129), 1)
            req(0x22, bytes(8), 3)
            send(b'bad')
            verify(dest, old)
            reply = req(op, rc=4 if op == 0x23 else 0)
            if op == 0x20:
                assert reply == b'YL02'
            req(0x23, rc=2)
            verify(dest, old)
        begin(dest, b'abc')
        send(b'a')
        req(0x23, rc=2)
        verify(dest, old)
    for fault in range(1, 6):
        req(1, bytes(fault))
        begin(1, b'abc', 5 if fault == 1 else 0)
        if fault > 1:
            req(0x22, bytes(4)+b'abc', 5 if fault == 2 else 0)
        if fault > 2:
            req(0x23, rc=4 if fault == 4 else 5)
        req(2)
        verify(1, old)
    verify(0, old)


if __name__ == '__main__':
    test_online()
    print('ARM RAM + injected SD: bounds, SHA, EOF, reset, rollback and 5 SD faults passed')
