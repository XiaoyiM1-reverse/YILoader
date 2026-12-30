import struct
import unittest

import check_p1a as m


def fixture(host=False):
    start = m.ENTRY if host else m.SLOT
    segs = [(m.SLOT, 4, 4, 5), (m.RW, 4, 32, 6)]
    if host:
        segs = [(start, 0x2300, 0x2300, 7), (start+0x2300, 32, 32, 6),
                (m.LOW, 0x10040, 0x10040, 4)]
    data = bytearray(0x200 + sum(s[1] for s in segs))
    struct.pack_into('<16sHHIIIIIHHHHHH', data, 0, b'\x7fELF\1\1\1', 2, 40, 1, start,
                     52, 160, 0x5000200, 52, 32, len(segs), 40, 4, 0)
    off = 0x200
    for i, (p, f, n, flags) in enumerate(segs):
        va = p + (m.UNC if i else 0)
        struct.pack_into('<8I', data, 52+32*i, 1, off, va, p if host else va, f, n, flags, 4)
        off += f
    if host:
        struct.pack_into('<10I', data, 200, 0, 1, 3, start+32, 544, m.STATE_SIZE, 0, 0, 32, 0)
        struct.pack_into('<10I', data, 240, 0, 2, 0, 0, 320, 32, 3, 1, 4, 16)
        struct.pack_into('<10I', data, 280, 0, 3, 0, 0, 352, 7, 0, 0, 1, 0)
        struct.pack_into('<IIIBBH', data, 336, 1, start+32, m.STATE_SIZE, 1, 0, 1)
        data[352:359] = b'\0state\0'
    return data


class Checks(unittest.TestCase):
    def test_expansion_budget(self):
        from mem_budget import projection, budget
        self.assertEqual(projection(64, 0)['margin'], 45024)
        self.assertEqual(projection(256, 0)['margin'], -151584)
        self.assertEqual(projection(64, 1)['extra_before_slot'], 32)
        self.assertTrue(projection(64, 45024)['fits_linker'])
        self.assertFalse(projection(64, 45025)['fits_linker'])
        self.assertFalse(projection(108, 0)['fits_linker'])
        self.assertFalse(budget(fixture(True), fixture())['baseline'][0]['hardware_verified'])

    def test_loader(self):
        report = m.check_loader(fixture(True))
        self.assertEqual(report['package'], 106528)
        self.assertEqual(report['host_stack'][0], m.UNC+m.ENTRY+32)

    def test_loader_bad(self):
        for pos, val in [(340, m.SLOT), (344, 4096), (96, m.ENTRY), (136, 0x10041),
                         (32, 0xfffffff0), (260, 0xffffffff), (-4, 1)]:
            with self.subTest(pos=pos):
                data = fixture(True)
                struct.pack_into('<I', data, pos, val)
                self.assertRaises(ValueError, m.check_loader, data)

    def test_zero_tail_limit(self):
        data = fixture()
        struct.pack_into('<I', data, 104, m.MID-m.RW)
        self.assertEqual(m.check_module(data)['rw_free'], 0)
        struct.pack_into('<I', data, 104, m.MID-m.RW+1)
        self.assertRaises(ValueError, m.check_module, data)

    def test_bad_header_view_flags_backing(self):
        for pos, val in [(24, m.SLOT+1), (28, 0xffffffff), (68, 3), (72, 5), (76, 7),
                         (80, 0), (80, 3), (88, 512), (92, m.RW), (96, m.RW), (108, 7)]:
            data = fixture()
            struct.pack_into('<I', data, pos, val)
            self.assertRaises(ValueError, m.check_module, data)
        self.assertRaises(ValueError, m.check_module, fixture()[:-1])

    def test_alias(self):
        for offset in (0, m.UNC, m.CACHE):
            self.assertEqual(m.physical(offset+m.SLOT, 32), m.SLOT)
        for bad in (0xfffffff, 0x5fffffff, 0xdfffffff, 0xffffffff, -1):
            self.assertRaises(ValueError, m.physical, bad, 2)
        data = fixture()
        struct.pack_into('<II', data, 92, m.SLOT+m.UNC, m.SLOT+m.UNC)
        with self.assertRaisesRegex(ValueError, 'physical overlap'):
            m.check_module(data)

    def test_guard_and_sp(self):
        sp = m.UNC+m.END
        data = bytearray(b'\xa6'*(m.SIZE+64))
        self.assertRaises(ValueError, m.check_guards, data, sp-8)
        for p in (m.LOW, m.MID, m.HIGH):
            damaged = data.copy()
            damaged[p-m.LOW+31] ^= 1
            self.assertRaises(ValueError, m.check_guards, damaged, sp)

    def test_cache_sequence(self):
        trace = m.cache_trace(32)
        self.assertEqual(trace[3:5], [['drop', 0xc15e4000, 0xc15f3fff],
                                     ['drop', 0x15e4000, 0x15f3fff]])
        m.verify_trace(trace, 32)
        for i in range(len(trace)):
            self.assertRaises(ValueError, m.verify_trace, trace[:i]+trace[i+1:], 32)
        trace[3], trace[4] = trace[4], trace[3]
        self.assertRaises(ValueError, m.verify_trace, trace, 32)

    def test_models(self):
        self.assertEqual(m.project('L2')['package'], 303136)
        self.assertLess(m.project('L2')['linker_margin'], 0)
        self.assertFalse(m.project('L1X')['execution_proven'])
        self.assertEqual(m.extended_fetch(m.RW-4, 4), [m.RW-32, m.RW])
        for bad in (m.SLOT, m.RW, m.RW-1, m.UNC+m.RW-4):
            self.assertRaises(ValueError, m.extended_fetch, bad, 4)
        for t in (60, 300):
            self.assertEqual(m.residency([(0, 65535), (t, 65535)]), t)
        for last in ((59, 65535), (300, 65534), (301, 65535), (0, 65535)):
            self.assertRaises(ValueError, m.residency, [(0, 65535), last])


if __name__ == '__main__':
    unittest.main()
