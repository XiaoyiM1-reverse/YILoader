"""Run with python (unicorn 2, arm-none-eabi-gcc/objcopy). No hardware."""
from pathlib import Path
import struct
import subprocess
import sys
import tempfile

from unicorn import Uc, UC_ARCH_ARM, UC_MODE_ARM
from unicorn.arm_const import UC_ARM_REG_SP, UC_ARM_REG_LR, UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_PC

sys.dont_write_bytecode = True
from gen_trusted import record

HERE = Path(__file__).resolve().parent
SDK = HERE.parents[1] / 'BetterM1-SDK/middleware/elf'
DATA, SLOT = 0x200000, 0x415e4000


def fixture(length):
    head = struct.pack('<16sHHIIIIIHHHHHH', b'\x7fELF\1\1\1', 2, 40, 1, 0x015e4000,
                       52, 0, 0x05000200, 52, 32, 2, 0, 0, 0)
    rx = struct.pack('<8I', 1, 128, 0x015e4000, 0x015e4000, 64, 64, 5, 32)
    rw = struct.pack('<8I', 1, 192, 0x415ee000, 0x415ee000, 4, 56, 6, 32)
    return (head + rx + rw).ljust(128, b'\0') + bytes(range(68)) + bytes(length-196)


def invalid_layouts():
    for offset, value in [(24, 0x015e4001), (52, 2), (60, 0x415e4000), (64, 0x415e4000),
                          (72, 0xa001), (76, 7), (80, 3), (88, 128), (92, 0x015ee000),
                          (96, 0x015ee000), (100, 57), (104, 0x3fe1), (108, 5)]:
        image = bytearray(fixture(256))
        struct.pack_into('<I', image, offset, value)
        try:
            record(bytes(image))
        except ValueError:
            continue
        raise AssertionError(f'accepted invalid ELF field at {offset}')


def build(tmp, images):
    paths = [tmp / f'{i}.elf' for i in range(3)]
    for path, image in zip(paths, images):
        path.write_bytes(image)
    subprocess.run([sys.executable, HERE/'gen_trusted.py', '-o', tmp/'yi_trusted.h', *paths], check=True)
    (tmp/'run.c').write_text('''
#include "yi_image.h"
static int read_at(void *ctx, uint32_t off, void *dst, uint32_t n) {
    for (unsigned i=0; i<n; ++i) ((uint8_t *)dst)[i] = ((uint8_t *)0x200000)[off+i];
    if (ctx && (uintptr_t)dst == 0x415e4000) ((uint8_t *)dst)[0] ^= 1;
    return 0;
}
int run(uint32_t size, void *fault) {
    struct yi_elf_reader rd = {read_at, fault, size};
    return yi_image_load(&rd, (uint32_t *)0x210000, (struct yi_elf_plan *)0x210100);
}
''', encoding='ascii')
    subprocess.run(['arm-none-eabi-gcc', '-mcpu=arm926ej-s', '-Os', '-Wall', '-Werror',
                    '-ffreestanding', '-nostdlib', '-ffunction-sections', '-Wl,--gc-sections',
                    '-Wl,-Ttext=0x100000,-e,run', '-I.', '-I', HERE, '-I', SDK, 'run.c',
                    HERE/'yi_image.c', SDK/'elf_loader.c', '-o', 'run.elf'], cwd=tmp, check=True)
    subprocess.run(['arm-none-eabi-objcopy', '-O', 'binary', 'run.elf', 'run.bin'], cwd=tmp, check=True)
    return struct.unpack_from('<I', (tmp/'run.elf').read_bytes(), 24)[0], (tmp/'run.bin').read_bytes()


def run(program, data, error, fault=False):
    entry, code = program
    cpu = Uc(UC_ARCH_ARM, UC_MODE_ARM)
    cpu.mem_map(0x100000, 0x120000)
    cpu.mem_write(0x100000, code)
    cpu.mem_map(SLOT, 0xe000)
    cpu.mem_write(SLOT, b'\xcc'*0xe000)
    cpu.mem_write(DATA, data)
    cpu.reg_write(UC_ARM_REG_SP, DATA)
    cpu.reg_write(UC_ARM_REG_LR, 0x110000)
    cpu.reg_write(UC_ARM_REG_R0, len(data))
    cpu.reg_write(UC_ARM_REG_R1, int(fault))
    cpu.emu_start(entry, 0x110000, count=50000000)
    assert cpu.reg_read(UC_ARM_REG_PC) == 0x110000
    assert cpu.reg_read(UC_ARM_REG_R0) == error
    plan = struct.unpack('<3I', cpu.mem_read(0x210100, 12))
    if error:
        assert plan == (0, 0, 0)
        if not fault:
            assert cpu.mem_read(SLOT, 0xe000) == b'\xcc'*0xe000
    else:
        assert plan == (2, 0x015e4000, 0x015e4000)
        ph = struct.unpack_from('<I', data, 28)[0]
        for i, addr in enumerate((SLOT, SLOT+0xa000)):
            _, off, _, _, size, mem, _, _ = struct.unpack_from('<8I', data, ph+32*i)
            assert cpu.mem_read(addr, mem) == data[off:off+size] + bytes(mem-size)
    assert cpu.mem_read(SLOT+0xdfe0, 32) == b'\xcc'*32


if __name__ == '__main__':
    invalid_layouts()
    batch = [fixture(x) for x in (247, 248, 256)]
    with tempfile.TemporaryDirectory(dir=HERE) as directory:
        program = build(Path(directory), batch)
        for image in batch:
            run(program, image, 0)
            run(program, image[:-1]+b'X', 5)
            run(program, image, 6, fault=True)
        run(program, batch[0][:-1], 4)
        same_size = [image.ljust(256, bytes([i+1])) for i, image in enumerate(batch)]
        program = build(Path(directory), same_size)
        for image in same_size:
            run(program, image, 0)
    print('13 ARM image cases and 13 invalid layouts passed')
    if len(sys.argv) > 1:
        if len(sys.argv) != 4:
            raise SystemExit('usage: test_image.py [hello.elf timer.elf logger.elf]')
        batch = [Path(path).read_bytes() for path in sys.argv[1:]]
        with tempfile.TemporaryDirectory(dir=HERE) as directory:
            program = build(Path(directory), batch)
            for image in batch:
                assert len(image) <= 0x10000, 'test harness uses a 64 KiB input slot'
                run(program, image, 0)
                run(program, image, 6, fault=True)
        print('3 supplied ELFs loaded and all 3 SD substitution cases blocked')
