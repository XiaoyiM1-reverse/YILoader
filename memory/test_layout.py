import json
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import check_layout as layout


HERE = Path(__file__).resolve().parent
GCC = shutil.which('arm-none-eabi-gcc')


def elf(*loads, entry=0):
    data = bytearray(512)
    struct.pack_into('<16sHHIIIIIHHH', data, 0, b'\x7fELF\x01\x01\x01', 2, 40, 1,
                     entry, 52, 0, 0x05000200, 52, 32, len(loads))
    for i, (va, pa, files, mem) in enumerate(loads):
        struct.pack_into('<8I', data, 52 + i * 32, 1, 256 + i * 16, va, pa,
                         files, mem, 6 if i else 5, 4)
    return data


def run(*args):
    return subprocess.run([sys.executable, '-B', str(HERE / 'check_layout.py'), *args],
                          capture_output=True, text=True)


class BudgetTests(unittest.TestCase):
    def test_snapshot(self):
        rows = layout.budgets()
        self.assertEqual([r['total'] for r in rows.values()], [46208, 91264, 287872, 550016, 812160])
        self.assertEqual(rows['L1']['package_free'], -13776)
        self.assertEqual(rows['L3']['plus_free'], 486272)
        self.assertEqual(layout.budgets(extra=486276)['L3']['plus_free'], -4)

    def test_policy(self):
        self.assertEqual(run('--extra', '31280').returncode, 0)
        self.assertEqual(run('--extra', '31284').returncode, 1)
        self.assertEqual(run('--extra', '-4').returncode, 2)
        self.assertEqual(run('--extra', '1').returncode, 2)
        self.assertEqual(run('--extra', '4294967296').returncode, 2)
        for level in ('L1', 'L2', 'L3', 'L4'):
            proc = run('--level', level)
            self.assertEqual(proc.returncode, 1)
            self.assertFalse(json.loads(proc.stdout)['fits_policy'])

    def test_windows(self):
        for view, end in layout.VIEWS:
            self.assertEqual(layout.physical(view + layout.BASE, layout.PLUS), layout.BASE)
            self.assertEqual(layout.physical(end - 1, 1), end - view - 1)
            self.assertRaises(ValueError, layout.physical, end - 1, 2)
        for start, size in ((0, 0), (0xffffffff, 2), (0x815da000, 1), (-1, 1)):
            self.assertRaises(ValueError, layout.physical, start, size)

    def test_overlap_after_normalization(self):
        p = layout.BASE + 32
        first = (p, p, 4, 32)
        for alias in (0x40000000, 0xC0000000):
            with self.assertRaisesRegex(ValueError, 'overlap'):
                layout.parse(elf(first, (alias + p + 28, p + 28, 4, 4), entry=p), True)
            layout.parse(elf(first, (alias + p + 32, p + 32, 4, 4), entry=p), True)
        for addr in (layout.BASE, layout.BASE + layout.PLUS, 0xffffffff):
            self.assertRaises(ValueError, layout.parse, elf(first, (addr, addr, 4, 4), entry=p), True)
        self.assertRaises(ValueError, layout.parse, elf((p, p + 4, 4, 4), entry=p), True)

    def test_main(self):
        first = (0, 0, 4, 8)
        data = elf(first, (0x3000, 0x3000, 4, 0x1020))
        report = layout.check_main(data)
        self.assertEqual(report['span'], 16416)
        self.assertEqual(report['loads'][1]['zero'], 0x101c)
        self.assertEqual(layout.check_main(elf((0, 0, 4, 20480)))['slot_free'], 0)
        for bad in (elf(first, (4, 4, 4, 4)), elf((0, 0, 4, 20481)), elf((0, 4, 4, 4)),
                    elf((0, 0, 4, 3)), elf(first, entry=4), elf(first, entry=2),
                    data[:51], data[:274], data + bytes(65537 - len(data))):
            self.assertRaises(ValueError, layout.check_main, bad)

    def test_module_stack(self):
        base = layout.SLOT_BASE
        report = layout.check_module(elf((base, base, 4, 16384), entry=base))
        self.assertEqual(report['image_free'], 0)
        self.assertEqual(report['stack_top'] - report['stack_start'], 4032)
        for addr, size in ((base - 4, 4), (base, 16385), (base + 16384, 4)):
            self.assertRaises(ValueError, layout.check_module, elf((addr, addr, 4, size), entry=addr))
        self.assertRaises(ValueError, layout.check_module,
                          elf((base + 0x40000000, base, 4, 4), entry=base + 0x40000000))
        self.assertEqual(run('--main', 'x', '--module', 'y').returncode, 2)

    def test_module_identity(self):
        base = layout.SLOT_BASE
        code = (base, base, 4, 4)
        rw = base + 4096
        layout.check_module(elf(code, (rw, rw, 4, 8), entry=base))
        for alias in (0x40000000, 0xC0000000):
            for va, pa in ((rw + alias, rw), (rw, rw + alias), (rw + alias, rw + alias)):
                with self.assertRaisesRegex(ValueError, 'identity'):
                    layout.check_module(elf(code, (va, pa, 4, 8), entry=base))
            with self.assertRaisesRegex(ValueError, 'identity'):
                layout.check_module(elf((base, base + alias, 4, 4), entry=base))

    def test_module_arm_entry(self):
        base = layout.SLOT_BASE
        for offset in (1, 2, 3):
            self.assertRaises(ValueError, layout.check_module, elf((base, base, 8, 8), entry=base + offset))
        self.assertRaises(ValueError, layout.check_module, elf((base, base, 3, 4), entry=base))
        layout.check_main(elf((0, 0, 2, 4), entry=1))  # MAIN keeps Thumb support

    def test_module_wx(self):
        base = layout.SLOT_BASE
        for index in (0, 1):
            for flags in (3, 7):
                data = elf((base, base, 4, 4), (base + 4, base + 4, 4, 4), entry=base)
                struct.pack_into('<I', data, 52 + index * 32 + 24, flags)
                with self.assertRaisesRegex(ValueError, r'W\+X'):
                    layout.check_module(data)

    def test_invalid_headers(self):
        for offset, value in ((4, 2), (5, 2), (18, 3), (39, 4), (44, 33), (52, 2), (80, 3)):
            data = elf((0, 0, 4, 4))
            data[offset] = value
            self.assertRaises(ValueError, layout.check_main, data)


@unittest.skipUnless(GCC, 'ARM linker unavailable')
class MonitorTests(unittest.TestCase):
    def link(self, path, size):
        source = (f'volatile unsigned char state[{size}];\n'
                  '__attribute__((section(".monitor.entry"))) void _start(void) { state[0] = 1; }')
        return subprocess.run([GCC, '-mcpu=arm926ej-s', '-marm', '-mfloat-abi=soft', '-Wall',
                               '-Wextra', '-Werror', '-ffreestanding', '-nostdlib', '-T',
                               str(HERE.parent / 'profiles' / 'monitor.ld'), '-x', 'c', '-',
                               '-o', str(path)], input=source, text=True, capture_output=True)

    def test_link_and_mutations(self):
        with tempfile.TemporaryDirectory(dir=HERE) as tmp:
            path = Path(tmp) / 'monitor.elf'
            proc = self.link(path, 128)
            self.assertEqual(proc.returncode, 0, proc.stderr)
            data = path.read_bytes()
            result = layout.check_monitor(data)
            self.assertEqual(result['package'], 53280)
            self.assertEqual(run('--monitor', str(path)).returncode, 0)
            if shutil.which('arm-none-eabi-objcopy'):
                body = path.with_suffix('.raw')
                subprocess.run(['arm-none-eabi-objcopy', '-O', 'binary', str(path), str(body)], check=True)
                expected = b''.join(data[s['offset']:s['offset'] + s['files']] for s in result['loads'])
                self.assertEqual(body.read_bytes(), expected)
                self.assertEqual(len(expected) + layout.HEADER, result['package'])
            ph = struct.unpack_from('<I', data, 28)[0]
            for i in (3, 6):
                corrupt = bytearray(data)
                corrupt[result['loads'][i]['offset']] ^= 1
                with self.assertRaisesRegex(ValueError, 'initialization'):
                    layout.check_monitor(corrupt)
            for i in (2, 4, 5, 7):
                corrupt = bytearray(data)
                corrupt[result['loads'][i]['offset']] ^= 1
                with self.assertRaisesRegex(ValueError, 'guard'):
                    layout.check_monitor(corrupt)
            for field in (4, 8, 12, 16, 20, 24):
                corrupt = bytearray(data)
                struct.pack_into('<I', corrupt, ph + 3 * 32 + field, 0)
                self.assertRaises(ValueError, layout.check_monitor, corrupt)
            self.assertNotEqual(self.link(path, 32768).returncode, 0)


if __name__ == '__main__':
    unittest.main()
