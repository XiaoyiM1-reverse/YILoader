"""Offline YILink tests; no pyserial dependency."""
from contextlib import redirect_stdout, redirect_stderr
import io
import json
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

import yilink as yl


class Clock:
    now = 0

    def monotonic(self):
        return self.now

    def sleep(self, seconds):
        self.now += seconds


class FakePort:
    port = 'COM8'
    dtr = closed = False
    heartbeat = True
    failure = None
    wrong = None

    def __init__(self, clock):
        self.clock = clock
        self.sent = []
        self.rx = bytearray()
        self.count = 0

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.closed = True

    def write(self, data):
        assert self.dtr
        (kind, seq, payload), = yl.Decoder().feed(data)
        self.sent.append((kind, seq))
        if kind == yl.HELLO:
            assert not payload
            payload = b'MON-01'
        elif kind == yl.STATUS:
            assert not payload
            payload = yl.STATUS_FIELDS.pack(12, 2, 0, 0)
        if self.wrong == kind:
            payload = b'x'
        if self.wrong == 'seq':
            seq += 1
        if self.wrong != 'silent':
            self.rx.extend(yl.encode(yl.LOG, 4, b'test\n\xff'))
            self.rx.extend(yl.encode(kind | 128, seq, payload))
        return len(data)

    def read(self, size):
        self.clock.sleep(0.05)
        if self.failure and self.clock.now >= 1.9:
            raise self.failure
        if self.heartbeat and self.clock.now >= self.count + 1:
            self.count += 1
            number = self.count * (2 if self.wrong == 'gap' else 1)
            values = yl.STATUS_FIELDS.pack(1000 * self.count, 3, 0, 0)
            self.rx.extend(yl.encode(yl.HEARTBEAT, number, values))
        size = min(size, 15)
        chunk = bytes(self.rx[:size])
        del self.rx[:size]
        return chunk


class Tests(unittest.TestCase):
    def test_vector(self):
        frame = bytes.fromhex('594c0102341203004142430624fcb0')
        self.assertEqual(yl.encode(2, 0x1234, b'ABC'), frame)
        for i in range(len(frame)):
            decoder = yl.Decoder()
            self.assertEqual(list(decoder.feed(b'noise' + frame[:i])), [])
            self.assertEqual(list(decoder.feed(frame[i:] + frame)), [(2, 0x1234, b'ABC')] * 2)

    def test_invalid(self):
        good = yl.encode(1, 0, bytes(128))
        self.assertEqual(len(list(yl.Decoder().feed(good))), 1)
        with self.assertRaises(ValueError):
            yl.encode(1, 0, bytes(129))
        for offset in (2, 6, 8, -1):
            bad = bytearray(good)
            bad[offset] ^= 1
            with self.assertRaises(ValueError):
                list(yl.Decoder().feed(bad))

    def test_cli_guard(self):
        with patch.dict('sys.modules', {'serial': None}), redirect_stdout(io.StringIO()), \
                redirect_stderr(io.StringIO()), patch('builtins.open') as op:
            self.assertEqual(yl.main(['--jsonl', 'unused']), 0)
            op.assert_not_called()
            for argv in (['--exec'], ['--wait', 'nan'], ['--duration', '0'], ['--timeout', 'inf']):
                with self.assertRaises(SystemExit):
                    yl.main(argv)

    def setUp(self):
        self.clock = Clock()
        self.port = FakePort(self.clock)
        self.serial = Mock(return_value=self.port)
        self.ports = lambda: [self.port.port] if self.clock.now > 0 else []

    def observe(self, expected):
        args = SimpleNamespace(wait=2, timeout=3, duration=4.5)
        out = io.StringIO()
        with patch.object(yl, 'time', self.clock), redirect_stdout(io.StringIO()):
            code = yl.run(args, yl.Reporter(out), self.ports, self.serial)
        events = [json.loads(s) for s in out.getvalue().splitlines()]
        self.assertEqual(events[-1]['event'], expected, events[-1])
        self.assertEqual(code, int(expected != 'done'))
        self.assertEqual(self.serial.called, self.port.closed)
        return events

    def test_success(self):
        events = self.observe('done')
        self.assertEqual(self.port.sent, [(1, 1), (3, 2), (2, 3)])
        self.assertEqual(events[-1]['heartbeats'], 4)
        self.assertGreaterEqual(events[-1]['duration_ms'], 4500)
        self.assertEqual(events[3]['payload_hex'], '746573740aff')
        self.assertEqual(events[3]['text'], 'test\n\ufffd')
        self.assertEqual(events[-2]['uptime_ms'], 4000)
        self.assertEqual(events[1]['t_ms'], 100)

    def test_wait(self):
        for result, expected in (([['COM1']], 'error'), ([[], ['COM1', 'COM2']], 'error'),
                                 ([[]] * 30, 'timeout')):
            self.ports = Mock(side_effect=result)
            self.observe(expected)
            self.serial.assert_not_called()

    def test_disconnect(self):
        original = self.ports
        self.ports = lambda: original() if self.clock.now < 2 else []
        self.observe('disconnected')

    def test_disappearance_after_read_error(self):
        self.port.failure = OSError('read failed')
        self.test_disconnect()

    def test_io_error(self):
        self.port.failure = OSError('read failed')
        self.observe('error')

    def test_bad_handshake_or_gap(self):
        for bad in (yl.HELLO, yl.STATUS, yl.PING, 'seq', 'gap'):
            with self.subTest(bad=bad):
                self.setUp()
                self.port.wrong = bad
                self.observe('error')

    def test_no_heartbeat(self):
        self.port.heartbeat = False
        self.assertEqual(self.observe('timeout')[-1]['reason'], 'heartbeat')

    def test_no_reply_despite_heartbeat(self):
        self.port.wrong = 'silent'
        self.assertEqual(self.observe('timeout')[-1]['reason'], 'hello')


if __name__ == '__main__':
    unittest.main()
