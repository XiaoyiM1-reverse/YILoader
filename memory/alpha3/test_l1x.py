import unittest

import check_l1x as x
from check_l1x import p


class L1X(unittest.TestCase):
    def test_arm_execution(self):
        self.assertEqual(len(set(x.SITES)), 3)
        for site in x.SITES:
            with self.subTest(site=hex(site)):
                report = x.probe(site)
                self.assertEqual(report['r0'], 0x5a5aa584)
                self.assertEqual(report['trace'][1], site)

    def test_reject_outside_extended_rx(self):
        for site in (x.FIRST - 4, x.FIRST + 2, x.LAST + 4, p.RW, p.MID,
                     p.END, p.UNC + x.FIRST, p.CACHE + x.FIRST):
            with self.subTest(site=hex(site)), self.assertRaisesRegex(ValueError, 'outside'):
                x.probe(site)

    def test_guard_and_sp_failures(self):
        ram = bytearray(b'\xa6' * (p.SIZE + 2 * p.LINE))
        for addr in (p.LOW, p.MID, p.HIGH):
            for offset in (0, p.LINE - 1):
                damaged = ram.copy()
                damaged[addr - p.LOW + offset] ^= 1
                with self.assertRaisesRegex(ValueError, f'guard {addr:#x}'):
                    p.check_guards(damaged, x.SP)
        with self.assertRaisesRegex(ValueError, 'stack pointer'):
            p.check_guards(ram, x.SP - 8)

    def test_expansion(self):
        self.assertEqual([(r['slot_kib'], r['package'], r['margin'], r['fits_linker'])
                          for r in x.budget()], [(64, 106528, 45024, True),
                                                (96, 139296, 12256, True),
                                                (256, 303136, -151584, False)])
        self.assertEqual(x.projection(96, 12256)['margin'], 0)
        self.assertEqual(x.projection(96, 12257)['margin'], -32)
        self.assertTrue(x.projection(107, 0)['fits_linker'])
        self.assertFalse(x.projection(108, 0)['fits_linker'])


if __name__ == '__main__':
    unittest.main()
