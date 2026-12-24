"""Provision a blank board from a native ESP-IDF 5.5.7 shell."""
import argparse
from getpass import getpass
import tempfile
from pathlib import Path
import re
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]


def compatible(probe):
    return bool(re.search(r'^Chip is ESP32-C3\b', probe, re.M) and
                re.search(r'^Detected flash size: 4MB$', probe, re.M))


def provision(folder, ssid, password, token, ca):
    if not (1 <= len(ssid.encode()) <= 32 and 8 <= len(password.encode()) <= 63 and
            re.fullmatch('[0-9a-f]{64}', token) and '\0' not in ssid + password):
        raise ValueError('Confira SSID, senha WPA2 e token individual.')
    cert = ca.read_text()
    if len(cert.encode()) >= 2500 or not cert.startswith('-----BEGIN CERTIFICATE-----'):
        raise ValueError('CA inválida')
    csv = 'key,type,encoding,value\nmino,namespace,,\n'
    for key, value in [('ssid',ssid),('psk',password),('token',token),('ca',cert)]:
        (folder/key).write_bytes(value.encode())
        csv += f'{key},file,string,{key}\n'
    (folder/'config.csv').write_text(csv)
    subprocess.run([sys.executable,'-m','esp_idf_nvs_partition_gen','generate',
                    'config.csv','mino.bin','0x4000'],cwd=folder,check=True,capture_output=True)
    return folder/'mino.bin'


def main():
    parser = argparse.ArgumentParser(description='Identificar a placa; só grava com --write')
    parser.add_argument('port')
    parser.add_argument('--write', action='store_true', help='Instalar a recuperação por USB')
    parser.add_argument('--ca', type=Path, default=Path.home()/'.config/mino-ota/ca.pem')
    parser.add_argument('--public-key', type=Path, default=Path.home()/'.config/mino-ota/release.pem')
    args = parser.parse_args()
    base = ['esptool.py', '--chip', 'esp32c3', '--port', args.port]
    probe = subprocess.check_output(base + ['flash_id'], text=True)
    print(probe)
    if not compatible(probe):
        sys.exit('Exigido ESP32-C3 com flash de 4 MB; nada gravado.')
    if not args.write:
        return
    build = ROOT / 'build-factory'
    subprocess.run([sys.executable, 'tests/check_build.py', 'build-factory', '1'],
                   cwd=ROOT, check=True)
    subprocess.run(['espsecure.py', 'verify_signature', '--version', '2',
                    '--keyfile', str(args.public_key.resolve()), 'mino-recovery-v2.bin'], cwd=build, check=True)
    if not sys.stdin.isatty():
        sys.exit('Provisionamento exige terminal interativo.')
    with tempfile.TemporaryDirectory() as tmp:
        config = provision(Path(tmp), input('SSID 2,4 GHz: '), getpass('Senha WPA2: '),
                           getpass('Token da placa: ').strip(), args.ca)
        subprocess.run(base + ['write_flash', '0x0', 'bootloader/bootloader.bin',
                               '0x8000', 'partition_table/partition-table.bin',
                               '0xd000', 'ota_data_initial.bin', '0x10000', 'mino-recovery-v2.bin',
                               '0x3d0000', str(config)], cwd=build, check=True)


if __name__ == '__main__':
    try:
        main()
    except (OSError, ValueError, subprocess.CalledProcessError) as exc:
        sys.exit(f'Erro: {exc}')