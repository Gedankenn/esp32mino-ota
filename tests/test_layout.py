import csv
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]


class Layout(unittest.TestCase):
    def test_flash_abi(self):
        path = ROOT / 'partitions.csv'
        self.assertTrue(path.is_file(), 'missing partition table')
        cursor = 0x9000
        parts = {}
        for row in csv.reader(path.read_text().splitlines()):
            if not row or row[0].startswith('#'):
                continue
            name, kind, sub, offset, size, flags = map(str.strip, row)
            start, size = int(offset, 0), int(size, 0)
            self.assertEqual(start, cursor)
            self.assertEqual(start % (65536 if kind == 'app' else 4096), 0)
            self.assertEqual(size % 4096, 0)
            self.assertGreater(size, 0)
            self.assertNotIn(name, parts)
            parts[name] = kind, sub, start, size
            cursor += size
        self.assertEqual(cursor, 4 * 1024 * 1024)
        self.assertEqual(parts['otadata'], ('data', 'ota', 0xd000, 8192))
        self.assertEqual(parts['factory'], ('app', 'factory', 0x10000, 0x160000))
        self.assertEqual(parts['ota_0'], ('app', 'ota_0', 0x170000, 0x260000))
        self.assertEqual([n for n,v in parts.items() if v[0] == 'app'], ['factory', 'ota_0'])
        self.assertEqual(parts['mino_cfg'], ('data', 'nvs', 0x3d0000, 0x4000))
        self.assertEqual(parts['appdata'], ('data', 'nvs', 0x3d4000, 0x2c000))