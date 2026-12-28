import hashlib
from pathlib import Path
import re
import unittest
from uuid import uuid4

from lab2c_reference import generate, local_path, sector_count


class ReferenceTests(unittest.TestCase):
    def setUp(self):
        tmp = Path.cwd() / f'lab2c-test-{uuid4().hex}'
        tmp.mkdir()
        self.addCleanup(tmp.rmdir)
        self.image = tmp / 'card.img'
        self.output = tmp / 'reference.h'
        self.addCleanup(self.image.unlink, missing_ok=True)
        self.addCleanup(self.output.unlink, missing_ok=True)

    def test_last_sector(self):
        sector = bytes(range(256)) * 2
        self.image.write_bytes(bytes(1024) + sector)
        digest = generate(self.image, 2, self.output)
        header = self.output.read_text('ascii')
        self.assertEqual(digest, hashlib.sha256(sector).hexdigest())
        self.assertIn(digest, header)
        self.assertIn('#define LAB2C_SECTOR_COUNT 3u', header)
        self.assertIn('#define LAB2C_LBA 2u', header)
        self.assertIn('static const unsigned char lab2c_reference[512]', header)
        values = re.findall(r'0x([0-9a-f]{2})', header)
        self.assertEqual(bytes.fromhex(''.join(values)), sector)

    def test_no_overwrite(self):
        self.image.write_bytes(bytes(512))
        self.output.write_bytes(b'keep')
        for path in (self.output, self.image):
            with self.assertRaises(FileExistsError):
                generate(self.image, 0, path)
        self.assertEqual(self.output.read_bytes(), b'keep')
        self.assertEqual(self.image.read_bytes(), bytes(512))

    def test_invalid_image_or_lba(self):
        for size, lba in [(0, 0), (513, 0), (512, -1), (512, 1)]:
            with self.subTest(size=size, lba=lba), self.assertRaises(ValueError):
                self.image.write_bytes(bytes(size))
                generate(self.image, lba, self.output)
        with self.assertRaises(ValueError):
            generate(self.image.parent, 0, self.output)
        self.assertFalse(self.output.exists())

    def test_capacity_limit_without_large_file(self):
        self.assertEqual(sector_count(0xffffffff * 512, 0xfffffffe), 0xffffffff)
        with self.assertRaises(ValueError):
            sector_count(2**32 * 512, 0)

    def test_device_names_without_io(self):
        for name in (r'\\.\PhysicalDrive0', r'\\?\GLOBALROOT\Device\Harddisk0',
                     '/dev/sda', 'NUL', 'COM1.img'):
            with self.subTest(name=name), self.assertRaises(ValueError):
                local_path(name)


if __name__ == '__main__':
    unittest.main()
