import io
import re
import stat
import struct
import unittest
from unittest.mock import Mock

from check_lab2c_layout import binding_header, check_layout


class LayoutTest(unittest.TestCase):
    def setUp(self):
        self.data = bytearray(1024 * 512)
        d = self.data
        d[510:512] = d[1022:1024] = b'\x55\xaa'
        d[450] = 0x0c
        struct.pack_into('<II', d, 454, 1, 12)
        d[512] = 0xeb
        struct.pack_into('<H', d, 512 + 11, 512)
        struct.pack_into('<HB', d, 512 + 14, 4, 2)
        struct.pack_into('<HH', d, 512 + 48, 1, 2)
        struct.pack_into('<II', d, 512 + 32, 12, 1)
        d[13 * 512] = 42
        self.image = Mock()
        self.image.stat.return_value.st_mode = stat.S_IFREG
        self.image.open.side_effect = lambda _: io.BytesIO(self.data)

    def test_boundary_layout(self):
        result = check_layout(self.image, 13, 1014)
        self.assertEqual((result['sectors'], result['fat32_end_lba_exclusive'], result['report_blocks']), (1024, 13, 10))
        self.assertEqual(len(result['reference_sha256']), 64)

    def test_invalid_extents(self):
        for source, report in ((12, 1014), (13, 12), (13, 1015), (22, 22), (1024, 22), (14, 22)):
            with self.subTest(source=source, report=report), self.assertRaises(ValueError):
                check_layout(self.image, source, report)

    def test_nonempty_report(self):
        self.data[-1] = 1
        with self.assertRaisesRegex(ValueError, 'fully zeroed'):
            check_layout(self.image, 13, 1014)

    def test_gpt_or_other_partition(self):
        self.data[466] = 0x07
        with self.assertRaisesRegex(ValueError, 'exactly one'):
            check_layout(self.image, 13, 22)
        self.data[466] = 0
        self.data[-512:-504] = b'EFI PART'
        with self.assertRaisesRegex(ValueError, 'GPT'):
            check_layout(self.image, 13, 22)

    def test_bad_geometry(self):
        struct.pack_into('<I', self.data, 512 + 32, 13)
        with self.assertRaisesRegex(ValueError, 'volume header'):
            check_layout(self.image, 13, 22)
        self.data.pop()
        with self.assertRaisesRegex(ValueError, 'geometry'):
            check_layout(self.image, 13, 22)

    def test_fat_extent_exceeds_volume(self):
        struct.pack_into('<I', self.data, 512 + 36, 7)
        with self.assertRaisesRegex(ValueError, 'volume header'):
            check_layout(self.image, 13, 22)

    def test_reserved_metadata_bounds(self):
        for fsinfo, backup, message in ((12, 2, 'metadata'),
                                        (1, 12, 'metadata'),
                                        (2, 2, 'backup FSInfo')):
            with self.subTest(fsinfo=fsinfo, backup=backup):
                struct.pack_into('<HH', self.data, 512 + 48, fsinfo, backup)
                with self.assertRaisesRegex(ValueError, message):
                    check_layout(self.image, 13, 22)

    def test_binding_contains_exact_reference_and_layout(self):
        ref = bytes(range(256)) * 2
        self.data[13 * 512:14 * 512] = ref
        header = binding_header(self.image, 13, 1014)
        self.assertIn('#define LC_BIND_REPORT_LBA 1014u', header)
        self.assertIn('#define LC_BIND_SECTORS 1024u', header)
        self.assertEqual(bytes(int(b, 16) for b in re.findall(r'0x([0-9a-f]{2})', header)), ref)
        self.data[-1] = 1
        with self.assertRaisesRegex(ValueError, 'fully zeroed'):
            binding_header(self.image, 13, 1014)


if __name__ == '__main__':
    unittest.main()
