"""ARM926 / Unicorn: single-slot RAM visibility and SD isolation."""
from hashlib import sha256
from pathlib import Path
from struct import pack, unpack_from
import subprocess
import tempfile

from unicorn import Uc, UC_ARCH_ARM, UC_MODE_ARM
from unicorn.arm_const import (UC_ARM_REG_SP, UC_ARM_REG_LR, UC_ARM_REG_R0,
                               UC_ARM_REG_R1, UC_ARM_REG_PC)

if __package__:
    from .test_online import BASE, DATA, HERE, SHIM, STOP
else:
    from test_online import BASE, DATA, HERE, SHIM, STOP


def build(tmp):
    (tmp / 'shim.c').write_text(SHIM, encoding='ascii')
    flags = ['arm-none-eabi-gcc', '-mcpu=arm926ej-s', '-Os', '-ffreestanding',
             '-Wall', '-Werror', '-DYL_SINGLE_SLOT=1']
    subprocess.run(flags + ['-Wextra', '-fanalyzer', '-c', HERE / 'yl_online.c'],
                   cwd=tmp, check=True)
    sizes = subprocess.check_output(['arm-none-eabi-size', 'yl_online.o'], cwd=tmp, text=True)
    print(sizes.strip())
    assert 8192 <= int(sizes.splitlines()[1].split()[2]) < 8192 + 128
    subprocess.run(flags + ['-nostdlib', f'-Wl,-Ttext={BASE:#x},-e,run', '-I', HERE,
                            'shim.c', 'yl_online.o', '-o', 'run.elf'], cwd=tmp, check=True)
    subprocess.run(['arm-none-eabi-objcopy', '-O', 'binary', 'run.elf', 'run.bin'],
                   cwd=tmp, check=True)
    cpu = Uc(UC_ARCH_ARM, UC_MODE_ARM)
    cpu.mem_map(BASE, 0x21000)
    cpu.mem_write(BASE, (tmp / 'run.bin').read_bytes())
    return cpu, unpack_from('<I', (tmp / 'run.elf').read_bytes(), 24)[0]


def test_single():
    with tempfile.TemporaryDirectory() as tmp:
        cpu, entry = build(Path(tmp))

    def req(op, payload=b'', rc=0):
        cpu.mem_write(DATA, payload)
        cpu.mem_write(DATA + 512, b'\xff' * 4)
        cpu.reg_write(UC_ARM_REG_SP, DATA)
        cpu.reg_write(UC_ARM_REG_LR, STOP)
        cpu.reg_write(UC_ARM_REG_R0, op)
        cpu.reg_write(UC_ARM_REG_R1, len(payload))
        cpu.emu_start(entry, STOP, count=10000000)
        assert cpu.reg_read(UC_ARM_REG_PC) == STOP
        assert cpu.reg_read(UC_ARM_REG_R0) == rc, (op, rc, cpu.reg_read(UC_ARM_REG_R0))
        if op >= 0x20:
            n, = unpack_from('<I', cpu.mem_read(DATA + 512, 4))
            assert n <= 124 and (not rc or not n)
            return bytes(cpu.mem_read(DATA + 256, n))

    def begin(data, rc=0, dest=0):
        req(0x21, pack('<BI32s', dest, len(data), sha256(data).digest()), rc)

    def send(data):
        for i in range(0, len(data), 124):
            req(0x22, pack('<I', i) + data[i:i + 124])

    def verify(data):
        for i in range(0, len(data), 124):
            assert req(0x24, pack('<BI', 0, i)) == data[i:i + 124]
        assert req(0x24, pack('<BI', 0, len(data))) == b''
        req(0x24, pack('<BI', 0, len(data) + 1), 3)

    full = bytes(range(256)) * 32
    begin(full)
    send(full)
    req(0x24, bytes(5), 2)
    req(0x23)
    begin(full + b'x', 3)
    begin(b'', 3)
    begin(b'x', 6, dest=1)
    req(1)
    begin(b'sd', dest=1)
    send(b'sd')
    req(0x23)
    req(2)
    verify(full)

    for op, fragment, status in [(2, b'new', 0), (0x20, b'n', 0), (0x25, b'new', 0),
                                 (0x23, b'n', 2), (0x23, b'bad', 4)]:
        begin(b'new')
        req(0x24, bytes(5), 2)
        req(0x22, pack('<I', 1) + b'x', 3)
        send(fragment)
        req(0x24, bytes(5), 2)
        req(op, rc=status)
        req(0x23, rc=2)
        req(0x24, bytes(5), 2)
        begin(b'ok')
        send(b'ok')
        req(0x23)
        verify(b'ok')
        assert req(0x24, pack('<BI', 1, 0)) == b'sd'


if __name__ == '__main__':
    test_single()
    print('ARM single slot: 8192 bytes, invalidation, failure, recovery and SD isolation passed')
