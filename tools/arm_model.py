"""Small ARM execution adapter for the synthetic Lab2-C register model."""
import struct

try:
    from unicorn import UC_ARCH_ARM, UC_MODE_ARM, UC_HOOK_CODE, Uc
    from unicorn.arm_const import UC_CPU_ARM_926, UC_ARM_REG_CPSR
    from unicorn.arm_const import UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3
    from unicorn.arm_const import UC_ARM_REG_SP, UC_ARM_REG_LR, UC_ARM_REG_PC
except ImportError as exc:
    raise SystemExit('Install model dependencies: python -m pip install -r requirements-model.txt') from exc


REGS = {0: UC_ARM_REG_R0, 1: UC_ARM_REG_R1, 2: UC_ARM_REG_R2, 3: UC_ARM_REG_R3,
        13: UC_ARM_REG_SP, 14: UC_ARM_REG_LR, 15: UC_ARM_REG_PC}
STACK = 0x41600000
STOP = 0x41610000
MMIO = (0x21a00000, 0x22810000, 0x30000000, 0x300a3000, 0x300a9000)


class Registers:
    def __init__(self, cpu):
        self.cpu = cpu

    def __getitem__(self, index):
        if isinstance(index, slice):
            return [self[i] for i in range(*index.indices(16))]
        return self.cpu.reg_read(REGS[index])

    def __setitem__(self, index, value):
        self.cpu.reg_write(REGS[index], value)


class Emu:
    def __init__(self):
        self.cpu = Uc(UC_ARCH_ARM, UC_MODE_ARM)
        self.cpu.ctl_set_cpu_model(UC_CPU_ARM_926)
        self.cpu.reg_write(UC_ARM_REG_CPSR, 0x13)
        self.r = Registers(self.cpu)
        self.pages = set()
        self.hooks = {}
        self.code_hooks = {}
        self.io_read = self.log_w = None
        self.load(STACK - 0x4000, bytes(0x4000))
        self.load(STOP, bytes(4))
        self.load(0x01300000, bytes(0x1000))
        for base in MMIO:
            self.cpu.mmio_map(base, 0x1000, self._read, base, self._write, base)
        self.cpu.hook_add(UC_HOOK_CODE, self._code, begin=0x01300000, end=0x01300fff)

    @property
    def pc(self):
        return self.r[15]

    @pc.setter
    def pc(self, value):
        self.r[15] = value

    def _code(self, cpu, address, size, _):
        if address in self.hooks and self.hooks[address](self):
            self.pc = self.r[14]
        elif address in self.code_hooks:
            self.code_hooks[address](self)
        else:
            raise AssertionError(f'unexpected synthetic callback {address:#x}')

    def _read(self, cpu, offset, size, base):
        return self.io_read(base + offset, size)

    def _write(self, cpu, offset, size, value, base):
        self.log_w(base + offset, size, value, self.pc)

    @staticmethod
    def is_io(addr):
        return addr & ~0xfff in MMIO

    def load(self, address, data):
        for page in range(address & ~0xfff, address + len(data), 0x1000):
            if page not in self.pages:
                self.cpu.mem_map(page, 0x1000)
                self.pages.add(page)
        self.cpu.mem_write(address, bytes(data))

    def w32(self, address, value):
        self.cpu.mem_write(address, struct.pack('<I', value))

    def read_bytes(self, address, size):
        return bytes(self.cpu.mem_read(address, size))

    def call(self, address, *args, max_insn):
        for i, value in enumerate(args[:4]):
            self.r[i] = value
        self.r[13] = STACK - 0x20
        for i, value in enumerate(args[4:]):
            self.w32(self.r[13] + 4*i, value)
        self.r[14] = STOP
        self.cpu.emu_start(address, STOP, count=max_insn)
        if self.pc != STOP:
            raise AssertionError(f'ARM function did not return before instruction limit: {self.pc:#x}')
        return self.r[0]
