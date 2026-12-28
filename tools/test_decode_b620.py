import struct
import unittest
from decode_b620 import decode,HEADER,FRAME,MAX_SECONDS,RUN_SECONDS,MAGIC

def report(status=0,elapsed=300000,overflow=0,postcheck=0):
    h=[MAGIC,1,0x13,7,1,status,100,elapsed,100,RUN_SECONDS,0,1,0,0,0,300,0x1000,0,overflow,postcheck,0]
    f=[0,1,0,0,0,0,0]*RUN_SECONDS+[0,0,0,0,0,0,0]*(MAX_SECONDS-RUN_SECONDS)
    words=h+f
    words[-1]=(-sum(words))&0xffffffff
    return struct.pack(f'<{len(words)}I',*words)

class DecodeB620Tests(unittest.TestCase):
    def test_valid_full_window(self):
        d=decode(report())
        self.assertTrue(d['passed'])
        self.assertEqual(d['count'],RUN_SECONDS)
        self.assertEqual(len(d['frames']),RUN_SECONDS)
        self.assertEqual(d['frames'][-1][0],0)
    def test_short_window_does_not_pass(self):
        self.assertFalse(decode(report(elapsed=299999))['passed'])
    def test_status_failure(self): self.assertFalse(decode(report(status=2))['passed'])
    def test_overflow_failure(self): self.assertFalse(decode(report(overflow=1))['passed'])
    def test_postcheck_failure(self): self.assertFalse(decode(report(postcheck=1))['passed'])
    def test_report_write_failure(self):
        raw=bytearray(report()); words=list(struct.unpack(f'<{len(raw)//4}I',raw)); words[4]=0
        words[-1]=(-sum(words[:-1]))&0xffffffff
        self.assertFalse(decode(struct.pack(f'<{len(words)}I',*words))['passed'])
    def test_bad_length(self):
        with self.assertRaisesRegex(ValueError,'length'): decode(report()[:-4])
    def test_bad_checksum(self):
        raw=bytearray(report()); raw[100]^=1
        with self.assertRaisesRegex(ValueError,'checksum'): decode(bytes(raw))

if __name__=='__main__': unittest.main()
