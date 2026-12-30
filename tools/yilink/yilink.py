"""Observe one new MON-01 CDC device. Dry run unless --execute is explicit."""
import argparse
from contextlib import nullcontext
import json
import math
import secrets
import struct
import sys
import time
import zlib


USB_ID = (0xFFFE, 0x0CDC)
HEADER = struct.Struct('<2sBBHH')
CRC = struct.Struct('<I')
STATUS_FIELDS = struct.Struct('<IIII')
HELLO, PING, STATUS, HEARTBEAT, LOG = range(1, 6)
RESPONSE = 0x80
MAX_PAYLOAD = 128


def encode(kind, seq, payload=b''):
    if len(payload) > MAX_PAYLOAD:
        raise ValueError('oversize payload')
    body = HEADER.pack(b'YL', 1, kind, seq, len(payload)) + payload
    return body + CRC.pack(zlib.crc32(body))


class Decoder:
    """Allow leading partial data at DTR; fail on corrupt framed evidence."""
    def __init__(self):
        self.buf = bytearray()

    def feed(self, data):
        buf = self.buf
        buf.extend(data)
        while len(buf) >= HEADER.size:
            start = buf.find(b'YL')
            if start == -1:
                del buf[:-1]
                return
            del buf[:start]
            if len(buf) < HEADER.size:
                return
            _, version, kind, seq, size = HEADER.unpack_from(buf)
            if version != 1 or size > MAX_PAYLOAD:
                raise ValueError('invalid YL header')
            end = HEADER.size + size
            if len(buf) < end + CRC.size:
                return
            if zlib.crc32(buf[:end]) != CRC.unpack_from(buf, end)[0]:
                raise ValueError('invalid YL CRC')
            payload = bytes(buf[HEADER.size:end])
            del buf[:end + CRC.size]
            yield kind, seq, payload


class Reporter:
    def __init__(self, stream):
        self.stream = stream
        self.start = time.monotonic()

    def __call__(self, event, **fields):
        elapsed = round((time.monotonic() - self.start) * 1000)
        line = json.dumps(dict(t_ms=elapsed, event=event, **fields))
        if self.stream:
            print(line, file=self.stream, flush=True)
        print(line, flush=True)


def wait_new(ports, wait, emit):
    if ports():
        raise ValueError('disconnect existing FFFE:0CDC first')
    emit('ready', usb='FFFE:0CDC', wait_s=wait)
    deadline = time.monotonic() + wait
    while time.monotonic() < deadline:
        found = ports()
        if len(found) > 1:
            raise ValueError('ambiguous FFFE:0CDC ports')
        if found:
            return found[0]
        time.sleep(0.1)
    raise TimeoutError('enumeration')


def check_port(ports, name):
    found = ports()
    if name not in found:
        raise ConnectionError(f'{name} disappeared')
    if len(found) != 1:
        raise ValueError('ambiguous FFFE:0CDC ports')


def status(payload):
    if len(payload) != STATUS_FIELDS.size:
        raise ValueError('invalid status length')
    uptime, requests, crc, header = STATUS_FIELDS.unpack(payload)
    return dict(uptime_ms=uptime, valid_requests=requests,
                crc_errors=crc, header_errors=header)


def observe(port, ports, args, emit):
    decoder = Decoder()
    requests = [(HELLO, 'hello', b''), (STATUS, 'status', b''),
                (PING, 'ping', secrets.token_bytes(16))]
    seq = 1
    hearts = 0
    last_seq = None
    port.dtr = True
    start = last_beat = next_check = time.monotonic()
    emit('connected', port=port.port, dtr=True, duration_s=args.duration)

    def send():
        kind, label, payload = requests[seq - 1]
        packet = encode(kind, seq, payload)
        if port.write(packet) != len(packet):
            raise OSError(f'short write: {label}')
        emit('request', command=label, seq=seq, payload_hex=payload.hex())
        return time.monotonic() + args.timeout

    deadline = send()
    while True:
        chunk = port.read(256)
        now = time.monotonic()
        if now >= next_check or now - start >= args.duration:
            check_port(ports, port.port)
            next_check = now + 0.25
        for kind, number, payload in decoder.feed(chunk):
            fields = dict(seq=number, payload_hex=payload.hex())
            if kind == LOG:
                emit('log', **fields, text=payload.decode('utf-8', 'replace'))
            elif kind == HEARTBEAT:
                gap = round((now - last_beat) * 1000)
                emit('heartbeat', **fields, **status(payload), gap_ms=gap)
                if last_seq is not None and number != (last_seq + 1) % 65536:
                    raise ValueError('heartbeat sequence discontinuity')
                last_seq, last_beat = number, now
                hearts += 1
            else:
                if seq > len(requests):
                    raise ValueError('unsolicited response')
                expected, label, sent = requests[seq - 1]
                if (kind, number) != (expected | RESPONSE, seq):
                    raise ValueError(f'unexpected response waiting for {label}')
                if expected == STATUS:
                    fields.update(status(payload))
                elif expected == HELLO:
                    if payload != b'MON-01':
                        raise ValueError('wrong monitor identity')
                    fields['text'] = 'MON-01'
                elif payload != sent:
                    raise ValueError('ping mismatch')
                emit(label, **fields)
                seq += 1
                if seq <= len(requests):
                    deadline = send()
        if seq <= len(requests) and now >= deadline:
            raise TimeoutError(requests[seq - 1][1])
        if now - last_beat >= args.timeout:
            raise TimeoutError('heartbeat')
        if now - start >= args.duration:
            if seq <= len(requests) or not hearts:
                raise TimeoutError('incomplete observation')
            return dict(duration_ms=round((now - start) * 1000), heartbeats=hearts)


def run(args, emit, ports, serial):
    try:
        name = wait_new(ports, args.wait, emit)
        try:
            with serial(name, 115200, timeout=0.05, write_timeout=1) as port:
                summary = observe(port, ports, args, emit)
        except (TimeoutError, ConnectionError):
            raise
        except OSError:
            # Windows can report a failed read before PnP drops the COM port.
            for _ in range(5):
                check_port(ports, name)
                time.sleep(0.1)
            check_port(ports, name)
            raise
    except TimeoutError as exc:
        emit('timeout', reason=str(exc))
    except ConnectionError as exc:
        emit('disconnected', reason=str(exc))
    except (OSError, ValueError) as exc:
        emit('error', reason=str(exc))
    except KeyboardInterrupt:
        emit('error', reason='interrupted')
        return 130
    else:
        emit('done', **summary)
        return 0
    return 1


def seconds(value):
    number = float(value)
    if not math.isfinite(number) or number <= 0:
        raise argparse.ArgumentTypeError('expected positive finite seconds')
    return number


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument('--execute', action='store_true', help='enable serial access')
    parser.add_argument('--wait', type=seconds, default=90, help='enumeration seconds')
    parser.add_argument('--duration', type=seconds, default=135, help='seconds after DTR')
    parser.add_argument('--timeout', type=seconds, default=3, help='reply / heartbeat seconds')
    parser.add_argument('--jsonl', help='also log to a new file')
    args = parser.parse_args(argv)
    if not args.execute:
        print('DRY RUN: wait for new FFFE:0CDC; DTR; hello/status/ping; monitor',
              args.duration, 's. Add --execute for serial access.')
        return 0
    try:
        import serial
        from serial.tools.list_ports import comports
    except ImportError:
        parser.error('install pyserial: python -m pip install pyserial')

    def ports():
        return [p.device for p in comports() if (p.vid, p.pid) == USB_ID]

    try:
        with (open(args.jsonl, 'x', encoding='utf-8') if args.jsonl else nullcontext()) as out:
            return run(args, Reporter(out), ports, serial.Serial)
    except OSError as exc:
        print(exc, file=sys.stderr)
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
