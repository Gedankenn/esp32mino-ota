"""Check actual ESP-IDF artifacts, not just the defaults file."""
import json
from pathlib import Path
import struct
import sys

build = Path(sys.argv[1] if len(sys.argv) > 1 else 'build')
assert (build / 'config/sdkconfig.json').exists(), 'no firmware built'
config = json.loads((build / 'config/sdkconfig.json').read_text())
for key in ('IDF_TARGET_ESP32C3', 'ESPTOOLPY_FLASHSIZE_4MB',
            'BOOTLOADER_APP_ROLLBACK_ENABLE', 'SECURE_SIGNED_ON_UPDATE',
            'SECURE_SIGNED_APPS_RSA_SCHEME', 'BOOTLOADER_FACTORY_RESET',
            'BOOTLOADER_OTA_DATA_ERASE', 'ESP_CONSOLE_USB_SERIAL_JTAG', 'MBEDTLS_HAVE_TIME_DATE'):
    assert config[key], key
assert config['ESP_MAIN_TASK_STACK_SIZE'] >= 16384
assert not config.get('SECURE_BOOT')
assert config['BOOTLOADER_NUM_PIN_FACTORY_RESET'] == 4
assert config['BOOTLOADER_DATA_FACTORY_RESET'] == ''
assert config['BOOTLOADER_HOLD_TIME_GPIO'] == 5
assert config['PARTITION_TABLE_OFFSET'] == 0x8000
recovery = 'MINO_FACTORY:BOOL=ON' in (build / 'CMakeCache.txt').read_text()
name = 'mino-recovery-v2' if recovery else 'mino-app-v2'
image = (build / (name + '.bin')).read_bytes()
assert image[0] == 0xe9 and struct.unpack_from('<H', image, 12)[0] == 5
assert image[80:112].split(b'\0')[0] == name.encode()
assert image[48:80].split(b'\0')[0] == sys.argv[2].encode()
assert len(image) % 4096 == 0 and image[-4096] == 0xe7
assert len(image) <= (0x160000 if recovery else 0x260000)
assert b'ota.stellacorp.com.br:8144' in image, 'HTTP host must match TLS name'
assert config['ESP_TASK_WDT_INIT'] and config['ESP_TASK_WDT_PANIC']
assert config['ESP_TASK_WDT_TIMEOUT_S'] == 10
boot = (build / 'bootloader/bootloader.bin').stat().st_size
assert boot <= 0x8000
files = json.loads((build / 'flasher_args.json').read_text())['flash_files']
assert {int(k, 16) for k in files} == {0, 0x8000, 0xd000, 0x10000}
print(f'{build}: ESP32-C3, signed v{sys.argv[2]}, {len(image)} bytes, bootloader {boot} bytes')