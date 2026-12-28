import contextlib
import io
import json
import struct
import unittest
from unittest.mock import patch

if __package__:
    from .decode_b69 import decode, jpeg_info, main
else:
    from decode_b69 import decode, jpeg_info, main


def frame(ms, shot=0, last=3):
    return [ms, 3, 0, 0x306, 0, 7, 2, 0, 0, 1, last, 0, 1, 0x201, shot]


def report(frames, **changes):
    n = len(frames)
    words = [0x39364259, 1, 0x13, 106, 1, 0, 0xfffffff0, 60003,
             n+2, n, 1, 4, n, n, n, 100]
    for f in frames:
        words.extend(f)
    words.extend([0] * (16216-len(words)))
    for k, v in changes.items():
        words[int(k)] = v
    return struct.pack('<16217I', *words, -sum(words) & 0xffffffff)


JPG = b'\xff\xd8' + bytes(509) + b'\xff\xd9'


def live(**changes):
    x = [0] * 256
    x[0] = x[254] = 0x564c314d
    x[1:7] = [1, 1, 720, 480, 513, 1535]
    x[8:11] = [511, 513, 38]
    x[253] = 2559
    x[255] = 0xd9ff0000
    for key, val in changes.items():
        x[int(key)] = val
    return (JPG + bytes(511))*2 + struct.pack('<256I', *x)


class TestB69(unittest.TestCase):
    def test_rollover_shots_and_samples(self):
        r = decode(report([frame(0, 0xfffffff0-1), frame(20, 4), frame(20, 4),
                           frame(1000, 70000, 1), frame(59999, 144)]))
        self.assertEqual(r['shot_anchors_ms'], [20, 160])
        self.assertEqual(r['retained_hits'], {'read': 4, 'write': 4, 'complete': 4})
        self.assertEqual(r['frames'][0]['freeze'], 2)
        self.assertEqual(r['read_polls'], 5)

    def test_capacity(self):
        frames = [frame(s*1000) for s in range(60) for _ in range(18)]
        self.assertEqual(len(decode(report(frames))['frames']), 1080)

    def test_aborted_clock(self):
        r = decode(report([frame(250)], **{'5': 1, '7': 10}))
        self.assertEqual(r['status'], 1)

    def test_invalid(self):
        data = report([])
        for bad in (data[:-1], data[:-1]+bytes([data[-1]^1]), report([frame(60000)]),
                    report([frame(2), frame(1)]), report([frame(100)]*19),
                    report([], **{'1': 2}), report([], **{'9': 1081}),
                    report([], **{'16': 1}), report([frame(1)], **{'12': 0})):
            with self.assertRaises(ValueError):
                decode(bad)

    def test_live(self):
        self.assertEqual(jpeg_info(JPG)['sectors_512'], 2)
        info = jpeg_info(live())
        self.assertEqual(info['sectors_512'], 6)
        self.assertEqual(info['live_index']['main_bytes'], 513)
        for k, v in [(2, 39), (6, 4000), (8, 512), (9, 510), (253, 0), (254, 0)]:
            self.assertEqual(jpeg_info(live(**{str(k): v}))['index_status'], 'invalid')

    def test_cli(self):
        output = io.StringIO()
        with patch('sys.argv', ['decode_b69', 'r.bin', 'p.jpg']), \
                patch('pathlib.Path.read_bytes', side_effect=[report([]), JPG]), \
                contextlib.redirect_stdout(output):
            main()
        self.assertEqual(json.loads(output.getvalue())['jpeg']['index_status'], 'not_detected')


if __name__ == '__main__':
    unittest.main()
