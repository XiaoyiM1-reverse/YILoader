"""Receive a bounded P1-A EasyLogger run, or validate synthetic framing offline."""
import argparse
import re
import time
import yilink as yl


def receive(port, emit):
    request = yl.encode(yl.HELLO, 1)
    if port.write(request) != len(request):
        raise IOError('short HELLO')
    decoder = yl.Decoder()
    expected = 0
    session = None
    deadline = time.monotonic() + 115
    while time.monotonic() < deadline:
        for kind, seq, payload in decoder.feed(port.read(512)):
            if expected == 0:
                if (kind, seq, payload) != (0x81, 1, b'LOGGER'):
                    raise ValueError('expected LOGGER identity')
                emit('hello', identity='LOGGER')
            else:
                match = re.fullmatch(rb'I/LOGGER +session=(\d+) (.*)\n', payload)
                tail = f'seq={expected}' if expected <= 1000 else 'done=1000 dropped=0'
                if kind != yl.LOG or seq != expected or not match or match[2] != tail.encode():
                    raise ValueError(f'invalid record at {expected}')
                if session is None:
                    session = match[1]
                if session != match[1]:
                    raise ValueError('session changed')
                emit('log', seq=seq, text=payload.decode().rstrip())
                if expected == 1001:
                    return
            expected += 1
    raise TimeoutError(f'incomplete, expected {expected}')


if __name__ == '__main__':
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('--execute', action='store_true', required=True)
    cli.add_argument('--out', required=True)
    args = cli.parse_args()
    import serial
    from serial.tools.list_ports import comports
    def ports():
        return [p.device for p in comports() if (p.vid, p.pid) == (0xfffe, 0x0cdc)]
    with open(args.out, 'x', encoding='utf8') as stream:
        emit = yl.Reporter(stream)
        name = yl.wait_new(ports, 60, emit)
        with serial.Serial(name, 115200, timeout=.1, write_timeout=1) as port:
            port.dtr = True
            receive(port, emit)
        emit('complete', records=1000)
