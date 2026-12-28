from io import BytesIO
import stat
import struct
import unittest
from unittest.mock import Mock

from decode_lab2c import audit_card, decode, read_report, reference_sector

SECTOR = bytes(range(256)) * 2


def sample(retries=0):
    events = []

    def add(kind, flags=0, cmd=0, arg=0, response=0, status=0, samples=0):
        events.append([kind, flags, cmd, arg, response, status, samples, 0])

    def issue(cmd, flags, arg, response):
        add(3, samples=1)
        add(3, 1, cmd, arg, 1, samples=1)
        if cmd == 7:
            add(3, 2, cmd, arg, 2, samples=1)
        add(4, flags, cmd, arg, response, samples=3 if cmd == 7 else 2)

    for step in range(4):
        add(0x100, step + 1, arg=1 << step)
    add(1, arg=128, status=100)
    issue(0, 0, 0, 0)
    issue(8, 26, 0x1aa, 0x1aa)
    for i in range(retries + 1):
        issue(55, 26, 0, 32)
        issue(41, 2, 0x40ff8000, 0xc0ff8000 if i == retries else 0)
    issue(2, 9, 0, 0)
    issue(3, 26, 0, 0xabcd0000)
    issue(7, 27, 0xabcd0000, 0)
    issue(13, 26, 0xabcd0000, 0x900)
    add(2, arg=9, status=8)
    issue(17, 58, 9, 0)
    add(3, 32, 17, 9, 32, samples=1)
    add(5, 512, 17, 9)
    add(3, 2, 17, 9, 2, samples=1)
    return events


def report(events, stage=7, result=0, dropped=0, raw_bytes=512, count=None, version=1, sectors=128):
    header = [0x3143324c, version, 4672, stage, result, 9, sectors,
              len(events) if count is None else count, dropped, 2, 1, 0x8007, 128, 195313, raw_bytes, 0]
    body = b''.join(struct.pack('<8I', *e) for e in events).ljust(4096, b'\0') + SECTOR
    header[-1] = (-sum(header) - sum(struct.unpack('<1152I', body))) & 0xffffffff
    return struct.pack('<16I', *header) + body


class TestLab2C(unittest.TestCase):
    def test_csd_trace(self):
        events = sample()
        events[4][3] = 8192
        i = next(i for i, e in enumerate(events) if e[:3] == [4, 26, 3]) + 1
        addr = 0xabcd0000
        events[i:i] = [[3, 0, 0, 0, 0, 0, 1, 0], [3, 1, 9, addr, 1, 0, 1, 0],
                       [4, 9, 9, addr, 0, 0, 2, 0], [6, 0, 9, addr, 7 << 8, 1 << 22, 0, 0]]
        self.assertTrue(decode(report(events, version=2, sectors=8192), SECTOR, 9)['passed'])
        events[i+3][4] = 6 << 8
        self.assertEqual(decode(report(events, version=2, sectors=8192), SECTOR, 9)['reason'],
                         'CSD capacity does not match plan')
        del events[i:i+4]
        self.assertFalse(decode(report(events, version=2, sectors=8192), SECTOR, 9)['passed'])

    def test_card_audit(self):
        before, after = Mock(), Mock()
        before.stat.return_value.st_mode = after.stat.return_value.st_mode = stat.S_IFREG
        before.samefile.return_value = False
        base = bytes(16 * 512)
        final = bytearray(base)
        final[2 * 512:12 * 512] = report(sample()).ljust(5120, b'\0')
        before.open.side_effect = lambda mode: BytesIO(base)
        after.open.side_effect = lambda mode: BytesIO(final)
        self.assertIsNone(audit_card(before, after, 2, 16))
        for off in (0, 1023, 6144, len(base)-1):
            final[off] = 1
            self.assertEqual(audit_card(before, after, 2, 16), off)
            final[off] = 0
        with self.assertRaisesRegex(ValueError, 'geometry'):
            audit_card(before, after, 2, 17)
        base = bytes(final)
        with self.assertRaisesRegex(ValueError, 'fully zeroed'):
            audit_card(before, after, 2, 16)
        before.samefile.return_value = True
        with self.assertRaisesRegex(ValueError, 'distinct'):
            audit_card(before, after, 2, 16)

    def test_card_report_extent(self):
        source = Mock()
        source.stat.return_value.st_mode = stat.S_IFREG
        raw = report(sample())
        data = bytes(512) + raw.ljust(5120, b'\0')
        source.open.side_effect = lambda mode: BytesIO(data)
        self.assertEqual(read_report(source, card_lba=1), raw)
        for lba in (0, 2, -1):
            with self.assertRaises(ValueError):
                read_report(source, card_lba=lba)
        data = data[:-1]+b'\xff'
        with self.assertRaisesRegex(ValueError, 'padding damaged'):
            read_report(source, card_lba=1)
        data = data[:-1]
        with self.assertRaisesRegex(ValueError, 'extent outside'):
            read_report(source, card_lba=1)

    def test_report_window(self):
        source = Mock()
        source.stat.return_value.st_mode = stat.S_IFREG
        raw = report(sample())
        data = b'\xff' * 64 + raw + b'\xff' * 16
        source.open.side_effect = lambda mode: BytesIO(data)
        self.assertTrue(decode(read_report(source, 64), SECTOR, 9)['passed'])
        for offset in (None, -4, 63, 84, 1 << 32):
            with self.assertRaises(ValueError):
                read_report(source, offset)
        with self.assertRaisesRegex(ValueError, 'invalid L2C1 header'):
            decode(read_report(source, 60), SECTOR, 9)
        data = raw
        self.assertEqual(read_report(source), raw)
        self.assertEqual(read_report(source, 0), raw)

    def test_whole_card_reference(self):
        image = Mock()
        image.stat.return_value.st_mode = stat.S_IFREG
        contents = bytes(9 * 512) + SECTOR + bytes(512)
        image.open.side_effect = lambda mode: BytesIO(contents)
        raw = report(sample())
        self.assertTrue(decode(raw, reference_sector(image, 9), 9)['passed'])
        self.assertFalse(decode(raw, reference_sector(image, 8), 9)['passed'])
        self.assertEqual(reference_sector(image, 10), bytes(512))
        for lba in (-1, 11, 1 << 32):
            with self.assertRaises(ValueError):
                reference_sector(image, lba)
        contents = SECTOR[:-1]
        with self.assertRaises(ValueError):
            reference_sector(image, 0)

    def test_ok_and_retries(self):
        for retry in (0, 2, 15):
            d = decode(report(sample(retry)), SECTOR, 9)
            self.assertTrue(d['passed'], d['reason'])
            self.assertEqual((d['first_diff'], d['differences']), (512, 0))

    def test_bad_structure(self):
        raw = report(sample())
        for broken in (raw[1:], raw + b'\0', raw[:-1] + b'\0', report([], stage=8),
                       report([], count=129), report([], raw_bytes=1)):
            with self.assertRaises(ValueError):
                decode(broken, SECTOR, 9)
        with self.assertRaises(ValueError):
            decode(raw, SECTOR[:-1], 9)

    def test_external_inputs(self):
        raw = report(sample())
        for ref, lba in ((None, 9), (SECTOR, None), (SECTOR, 10)):
            d = decode(raw, ref, lba)
            self.assertFalse(d['passed'])
            self.assertIsNone(d['differences'])
        d = decode(raw, SECTOR[:5] + b'XX' + SECTOR[7:], 9)
        self.assertFalse(d['passed'])
        self.assertEqual((d['first_diff'], d['differences']), (5, 2))

    def test_incomplete_read(self):
        for field in (dict(stage=6), dict(result=3), dict(dropped=1), dict(raw_bytes=0)):
            d = decode(report(sample(), **field), SECTOR, 9)
            self.assertFalse(d['passed'])
            self.assertIsNone(d['differences'])
            self.assertEqual(d['raw'], SECTOR)

    def test_handshake_and_exactly_one_read(self):
        e = sample()
        for bad in (e[1:], [e[1], e[0], *e[2:]], e[:-1], e + e[-7:], e[:-4] + e[-3:],
                    e[:-3] + [e[-2], e[-3], e[-1]]):
            self.assertFalse(decode(report(bad), SECTOR, 9)['passed'])

    def test_failed_event_even_with_success_header(self):
        for i, column, value in [(0, 3, 0), (3, 7, 1), (-4, 3, 10), (-4, 4, 0x80000000),
                                  (-3, 4, 0), (-2, 1, 511), (-1, 4, 0x208002), (-1, 7, 3)]:
            events = sample()
            events[i][column] = value
            d = decode(report(events), SECTOR, 9)
            self.assertFalse(d['passed'])
            self.assertEqual(d['raw'], SECTOR)
            self.assertIsNone(d['differences'])


if __name__ == '__main__':
    unittest.main()
