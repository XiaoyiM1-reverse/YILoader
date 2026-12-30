"""Measure re-enumeration and a fresh YILink handshake. No I/O by default."""
import argparse
import secrets
import time

if __package__:
    from . import yilink as yl
else:
    import yilink as yl


def reconnect(old, identity, ports, serial, emit, *, wait=30, timeout=10, clock=time):
    """After closing old, require its disappearance before probing the new owner."""
    start = clock.monotonic()
    deadline = start + wait

    def pause():
        clock.sleep(min(0.05, max(0, deadline - clock.monotonic())))

    def scan():
        names = ports()
        if len(names) > 1:
            raise ValueError('ambiguous FFFE:0CDC ports')
        return names[0] if names else None

    name = scan()
    while name == old:
        if clock.monotonic() >= deadline:
            raise TimeoutError('old port still present')
        pause()
        name = scan()
    lost = clock.monotonic()
    if lost >= deadline:
        raise TimeoutError('removal')
    deadline = lost + timeout

    def elapsed():
        return round((clock.monotonic() - lost) * 1000)

    emit('removed', port=old, wait_ms=round((lost - start) * 1000))
    seen = candidate = None
    while clock.monotonic() < deadline:
        if candidate is not None and name != candidate:
            raise ConnectionError('candidate changed during open')
        if name:
            if seen is None:
                candidate = name
                seen = elapsed()
                emit('enumerated', port=name, elapsed_ms=seen)
            try:
                port = serial(name, 115200, timeout=0.05, write_timeout=1)
            except OSError:
                emit('open_retry', port=name, elapsed_ms=elapsed())
            else:
                break
        pause()
        name = scan()
    else:
        raise TimeoutError('enumeration/open')

    with port:
        yl.check_port(ports, name)
        port.dtr = True
        opened = elapsed()
        emit('opened', port=name, elapsed_ms=opened)
        decoder = yl.Decoder()
        nonce = secrets.token_bytes(16)
        for seq, (kind, data, expected) in enumerate(((yl.HELLO, b'', identity),
                                                       (yl.PING, nonce, nonce)), 1):
            if clock.monotonic() >= deadline:
                raise TimeoutError('handshake')
            packet = yl.encode(kind, seq, data)
            if port.write(packet) != len(packet):
                raise OSError('short write')
            received = False
            while not received:
                chunk = port.read(256)
                if clock.monotonic() >= deadline:
                    raise TimeoutError('handshake')
                for frame in decoder.feed(chunk):
                    if frame[0] in (yl.LOG, yl.HEARTBEAT):
                        emit('async', kind=frame[0], seq=frame[1], payload_hex=frame[2].hex())
                        continue
                    if received or frame != (kind | yl.RESPONSE, seq, expected):
                        raise ValueError('unexpected reconnect response')
                    received = True
            yl.check_port(ports, name)
            if kind == yl.HELLO:
                hello = elapsed()
                emit('hello', identity=identity.decode('ascii'), elapsed_ms=hello)
        if clock.monotonic() >= deadline:
            raise TimeoutError('handshake')
        result = dict(port=name, enum_ms=seen, open_ms=opened, hello_ms=hello,
                      reconnect_ms=elapsed())
    emit('reconnected', **result)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument('--execute', action='store_true')
    parser.add_argument('--identity', choices=['LOGGER', 'MON-01'], default='LOGGER')
    parser.add_argument('--wait', type=yl.seconds, default=30)
    parser.add_argument('--timeout', type=yl.seconds, default=10)
    args = parser.parse_args()
    if not args.execute:
        print('DRY RUN: observe removal, re-open FFFE:0CDC, HELLO', args.identity, '+ PING')
        return 0
    import serial
    from serial.tools.list_ports import comports

    def ports():
        return [p.device for p in comports() if (p.vid, p.pid) == yl.USB_ID]

    emit = yl.Reporter(None)
    try:
        old, = ports()
        emit('watch', port=old)
        reconnect(old, args.identity.encode(), ports, serial.Serial, emit,
                  wait=args.wait, timeout=args.timeout)
    except (OSError, ValueError) as exc:
        emit('error', reason=str(exc))
        return 1
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
