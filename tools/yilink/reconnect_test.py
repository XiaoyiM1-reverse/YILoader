"""Deterministic timing; no serial or wall-clock access."""
import unittest

if __package__:
    from . import reconnect
else:
    import reconnect
yl = reconnect.yl


class Simulation:
    ms = 0
    port = 'COM7'
    identity = b'LOGGER'
    closed = False
    corrupt = False
    stale = False
    dtr = False

    def monotonic(self):
        return self.ms / 1000

    def sleep(self, seconds):
        self.ms += max(1, round(seconds * 1000))

    def ports(self):
        if self.ms < 100:
            return ['COM7']
        return [self.port] if self.ms >= 350 else []

    def serial(self, name, *args, **kwargs):
        if self.ms < 450:
            raise OSError('busy')
        return self

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.closed = True

    def write(self, packet):
        (kind, seq, data), = yl.Decoder().feed(packet)
        reply = self.identity if kind == yl.HELLO else data
        if self.stale and kind == yl.PING:
            reply = b'old'
        out = yl.encode(yl.LOG, 1, b'ready') + yl.encode(kind | yl.RESPONSE, seq, reply)
        if self.corrupt:
            out = out[:-1] + bytes([out[-1] ^ 1])
        self.parts = [out[:7], out[7:]]
        return len(packet)

    def read(self, size):
        self.ms += 10
        return self.parts.pop(0)


class Timing(unittest.TestCase):
    def run_case(self, sim, **kwargs):
        return reconnect.reconnect('COM7', b'LOGGER', sim.ports, sim.serial,
                                   lambda *a, **kw: None, clock=sim, **kwargs)

    def test_ten(self):
        for i in range(10):
            sim = Simulation()
            sim.port = 'COM8' if i % 2 else 'COM7'
            self.assertEqual(self.run_case(sim), dict(port=sim.port, enum_ms=250,
                             open_ms=350, hello_ms=370, reconnect_ms=390))
            self.assertTrue(sim.closed and sim.dtr)

    def test_timeout(self):
        for args in (dict(wait=.05), dict(timeout=.2), dict(timeout=.3), dict(timeout=.38)):
            with self.assertRaises(TimeoutError):
                self.run_case(Simulation(), **args)

    def test_bad_response(self):
        for key, value in [('identity', b'MON-01'), ('corrupt', True), ('stale', True)]:
            sim = Simulation()
            setattr(sim, key, value)
            with self.assertRaises(ValueError):
                self.run_case(sim)
            self.assertTrue(sim.closed)

    def test_ambiguous(self):
        sim = Simulation()
        sim.ports = lambda: ['COM7', 'COM8']
        with self.assertRaises(ValueError):
            self.run_case(sim)


if __name__ == '__main__':
    unittest.main()
