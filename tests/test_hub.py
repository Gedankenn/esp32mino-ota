import hashlib
import secrets
import tempfile
import unittest
from pathlib import Path
from fastapi.testclient import TestClient
from hub.server import create_app

ROOT = Path(__file__).resolve().parents[1]
MAC = 'aabbcc110022'


def bearer(token):
    return {'Authorization': 'Bearer ' + token}


class Fleet(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.admin = secrets.token_hex(32)
        self.client = TestClient(create_app(Path(temp.name), self.admin,
                                            Path.home()/'.config/mino-ota/release.pem'))
        self.addCleanup(self.client.close)
        self.a = bearer(self.admin)
        self.b = self.enrol(MAC)

    def enrol(self, mac):
        resp = self.client.post('/admin/boards', headers=self.a,
                                json={'mac': mac, 'name': 'Bancada'})
        self.assertEqual(resp.status_code, 200, resp.text)
        return bearer(resp.json()['token'])

    def ping(self, mode='recovery', job=0, version=1, mac=MAC):
        return self.client.post('/v1/check', headers=self.b, json=dict(
            mac=mac, mode=mode, uptime=9, heap=80000, reset=1, rssi=-49, job=job, version=version))

    def fleet(self):
        return self.client.get('/admin/fleet', headers=self.a).json()['boards']

    def test_auth_binding(self):
        for hdr in ({}, self.b):
            self.assertEqual(self.client.get('/admin/fleet', headers=hdr).status_code, 401)
        self.assertEqual(self.ping(mac='aa0000111111').status_code, 403)
        self.assertEqual(self.ping().text, '0')
        self.assertEqual(self.fleet()[0]['rssi'], -49)
        self.assertNotIn('token', str(self.fleet()))
        self.assertEqual(self.client.get('/admin/history/'+MAC, headers=self.a).json()['points'][0]['heap'], 80000)
        self.assertEqual(self.client.post('/admin/revoke/'+MAC, headers=self.a).status_code, 200)
        self.assertEqual(self.ping().status_code, 401)

    def upload(self, data):
        return self.client.post('/admin/images', headers=self.a, content=data)

    def queue(self, sha):
        return self.client.post('/admin/jobs', headers=self.a, json={'mac':MAC,'sha':sha,'confirm':True})

    def test_orphan_trial_does_not_confirm(self):
        self.assertEqual(self.ping('trial', 1, 2).status_code, 409)

    def test_old_order_never_starts_after_outage(self):
        from unittest.mock import patch
        import time
        data = (ROOT/'build/mino-app-v2.bin').read_bytes()
        sha = self.upload(data).json()['sha']
        self.ping()
        job = self.queue(sha).json()['id']
        future = int(time.time()) + 301
        with patch('hub.server.time.time', return_value=future):
            self.assertEqual(self.client.get(f'/v1/image/{job}',headers=self.b).status_code,409)
            self.assertEqual(self.ping().text,'0')
            self.assertGreater(self.queue(sha).json()['id'],job)

    def test_release_and_single_attempt(self):
        data = (ROOT/'build/mino-app-v2.bin').read_bytes()
        version = int(data[48:80].split(b'\0')[0])
        self.assertEqual(self.upload((ROOT/'build-factory/mino-recovery-v2.bin').read_bytes()).status_code, 422)
        bad = bytearray(data)
        bad[1900] ^= 1
        self.assertEqual(self.upload(bytes(bad)).status_code, 422)
        self.assertEqual(self.upload(data).status_code, 200)
        sha = hashlib.sha256(data).hexdigest()
        self.assertEqual(self.queue(sha).status_code, 409)  # board not seen
        self.ping('app')
        self.assertEqual(self.client.post('/admin/jobs',headers=self.a,json={'mac':MAC,'sha':sha}).status_code,422)
        job = self.queue(sha).json()['id']
        self.assertEqual(self.queue(sha).status_code,409)
        self.assertEqual(self.ping('app').text, f'{job} {version} {len(data)} {sha}')
        path = f'/v1/image/{job}'
        self.assertEqual(self.client.get(path,headers=self.b).status_code,409)
        self.assertEqual(self.ping().text.split()[0],str(job))
        other = self.enrol('aabbcc110033')
        self.assertEqual(self.client.get(path,headers=other).status_code,404)
        self.assertEqual(self.client.get(path,headers=self.b).content, data)
        self.assertEqual(self.client.get(path,headers=self.b).status_code,409)
        self.assertEqual(self.ping('recovery',job).text, '0')
        self.assertEqual(self.ping('recovery',job).text, '0')
        history = lambda: self.client.get('/admin/history/'+MAC,headers=self.a).json()['jobs'][0]['state']
        self.assertEqual(history(), 'failed')
        next_id = self.queue(sha).json()['id']
        self.assertGreater(next_id,job)
        self.assertEqual(self.ping('recovery', job).text.split()[0],str(next_id))
        self.assertEqual(self.client.get(f'/v1/image/{next_id}',headers=self.b).content,data)
        self.assertEqual(self.ping('trial',next_id,version).text, '0')
        self.assertEqual(history(),'trial')
        self.assertEqual(self.ping('trial',next_id,version).text,'0')  # lost reply
        self.assertEqual(self.ping('app',next_id,version).text, '0')
        self.assertEqual(history(),'confirmed')
        self.assertEqual(self.queue(sha).status_code,409)
