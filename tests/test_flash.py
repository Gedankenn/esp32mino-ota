import unittest
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
import flash


class Probe(unittest.TestCase):
    def test_chip_and_size(self):
        self.assertTrue(flash.compatible('Chip is ESP32-C3 (QFN32)\nDetected flash size: 4MB\n'))
        self.assertFalse(flash.compatible('Chip is ESP32-C3\nDetected flash size: 2MB'))
        self.assertFalse(flash.compatible('Chip is ESP32-S3\nDetected flash size: 4MB'))
        self.assertFalse(flash.compatible('Chip is ESP32-C3\nDetected flash size: 4MB?'))
        self.assertFalse(flash.compatible(''))

    def test_private_partition(self):
        import tempfile
        import secrets
        with tempfile.TemporaryDirectory() as folder:
            key = secrets.token_hex(32)
            path = flash.provision(Path(folder), 'Mino, teste', 'a,b,"123456', key,
                                   Path.home()/'.config/mino-ota/ca.pem')
            self.assertEqual(path.stat().st_size,0x4000)
            for x in (b'Mino, teste',b'a,b,"123456',key.encode(),b'BEGIN CERTIFICATE'):
                self.assertIn(x,path.read_bytes())
            with self.assertRaises(ValueError):
                flash.provision(Path(folder), 'SSID', 'a', key, Path('unused'))
