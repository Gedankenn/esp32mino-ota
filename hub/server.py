"""LAN-only Mino hub. One SQLite transaction per state change."""
from contextlib import contextmanager
import hashlib
from pathlib import Path
import re
import secrets
import sqlite3
import subprocess
import sys
import tempfile
import time
from typing import Literal

from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.responses import FileResponse, PlainTextResponse
from pydantic import BaseModel, Field

LIMIT = 0x260000
QUEUE_TTL = 300
HERE = Path(__file__).resolve().parent


class Identity(BaseModel):
    mac: str = Field(pattern='^[0-9a-f]{12}$')


class Board(Identity):
    name: str = Field(min_length=1, max_length=48)


class Order(Identity):
    sha: str = Field(pattern='^[0-9a-f]{64}$')
    confirm: Literal[True]


def verify_image(payload, key):
    version = payload[48:80].split(b'\0')[0]
    if not (8192 <= len(payload) <= LIMIT and not len(payload) % 4096 and
            payload[0] == 0xe9 and payload[12:14] == b'\x05\x00' and
            payload[80:112].split(b'\0')[0] == b'mino-app-v2' and
            re.fullmatch(rb'[1-9][0-9]{0,9}',version) and int(version) <= 4294967295 and
            payload[-4096] == 0xe7):
        raise HTTPException(422, 'Esperado binário assinado de aplicação Mino v2 para ESP32-C3')
    with tempfile.TemporaryDirectory() as temp:
        image = Path(temp)/'image.bin'
        image.write_bytes(payload)
        try:
            result = subprocess.run([sys.executable, '-m','espsecure','verify_signature','--version','2',
                                     '--keyfile',str(key),str(image)],capture_output=True,timeout=15)
        except (OSError,subprocess.TimeoutExpired) as exc:
            raise HTTPException(503, 'Verificador indisponível') from exc
        if result.returncode or b'verification successful using the supplied key' not in result.stdout:
            raise HTTPException(422, 'Assinatura rejeitada')
    return int(version)


class Report(Identity):
    mode: Literal['app', 'trial', 'recovery']
    version: int = Field(ge=1, le=4294967295)
    uptime: int = Field(ge=0, le=4294967295)
    heap: int = Field(ge=0, le=1048576)
    reset: int = Field(ge=0, le=255)
    rssi: int = Field(ge=-128, le=10)
    job: int = Field(ge=0, le=4294967295)


def token(req):
    m = re.fullmatch(r'Bearer ([0-9a-f]{64})', req.headers.get('authorization', ''))
    if not m:
        raise HTTPException(401, 'Credencial necessária')
    return m[1]


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


def device(db, req):
    row = db.execute('SELECT * FROM boards WHERE keyhash=?', (digest(token(req)),)).fetchone()
    if not row:
        raise HTTPException(401, 'Placa não autorizada')
    return row


def create_app(data: Path, admin: str, public_key: Path):
    if not re.fullmatch('[0-9a-f]{64}', admin) or not public_key.is_file():
        raise RuntimeError('Provisionar chaves antes de iniciar')
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)

    @contextmanager
    def connect(write=False):
        db = sqlite3.connect(data/'fleet.sqlite', timeout=5)
        db.row_factory = sqlite3.Row
        try:
            with db:
                db.execute('PRAGMA foreign_keys=ON')
                if write:
                    db.execute('BEGIN IMMEDIATE')
                yield db
        finally:
            db.close()

    with connect() as db:
        db.executescript('''
          PRAGMA journal_mode=WAL;
          CREATE TABLE IF NOT EXISTS boards(mac TEXT PRIMARY KEY,name TEXT,keyhash TEXT UNIQUE,
             seen INTEGER,mode TEXT,version INTEGER,rssi INTEGER,heap INTEGER,uptime INTEGER,
             reset INTEGER,job INTEGER DEFAULT 0);
          CREATE TABLE IF NOT EXISTS samples(mac TEXT REFERENCES boards,ts INTEGER,rssi INTEGER,heap INTEGER);
          CREATE INDEX IF NOT EXISTS recent ON samples(mac,ts);
          CREATE TABLE IF NOT EXISTS images(sha TEXT PRIMARY KEY,version INTEGER,size INTEGER,bin BLOB);
          CREATE TABLE IF NOT EXISTS jobs(id INTEGER PRIMARY KEY AUTOINCREMENT,mac TEXT REFERENCES boards,
             sha TEXT REFERENCES images,created INTEGER,state TEXT,updated INTEGER);
          CREATE UNIQUE INDEX IF NOT EXISTS active ON jobs(mac)
             WHERE state IN ('queued','issued','trial');
        ''')

    @app.middleware('http')
    async def guard(req: Request, call_next):
        try:
            if req.url.path.startswith('/admin/') and not secrets.compare_digest(token(req), admin):
                raise HTTPException(401, 'Credencial inválida')
            if req.method == 'POST':
                limit = LIMIT if req.url.path == '/admin/images' else 2048
                length = req.headers.get('content-length', '')
                if not re.fullmatch('[0-9]{1,8}', length) or int(length) > limit or 'transfer-encoding' in req.headers:
                    raise HTTPException(413, 'Tamanho inválido')
        except HTTPException as exc:
            return PlainTextResponse(exc.detail, status_code=exc.status_code, headers={'Cache-Control':'no-store'})
        resp = await call_next(req)
        resp.headers['Cache-Control'] = 'no-store'
        resp.headers['X-Content-Type-Options'] = 'nosniff'
        resp.headers['Content-Security-Policy'] = ("default-src 'none'; script-src 'self'; style-src 'self'; font-src 'self'; "
                                                   "connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'")
        return resp

    @app.get('/')
    def index():
        return FileResponse(HERE/'index.html')

    @app.get('/archivo.woff2')
    def font():
        return FileResponse(HERE/'archivo.woff2', media_type='font/woff2')

    @app.get('/app.js')
    def js():
        return FileResponse(HERE/'app.js', media_type='text/javascript')

    @app.get('/app.css')
    def css():
        return FileResponse(HERE/'app.css')

    @app.post('/admin/boards')
    def register(info: Board):
        value = secrets.token_hex(32)
        with connect(True) as db:
            if not info.name.strip():
                raise HTTPException(422, 'Nome vazio')
            row = db.execute('SELECT keyhash FROM boards WHERE mac=?', (info.mac,)).fetchone()
            if row and row[0] is not None:
                raise HTTPException(409, 'MAC já cadastrado')
            db.execute('INSERT INTO boards(mac,name,keyhash) VALUES (?,?,?) ON CONFLICT(mac) '
                       'DO UPDATE SET name=excluded.name,keyhash=excluded.keyhash,seen=NULL,mode=NULL,'
                       'version=NULL,rssi=NULL,heap=NULL,uptime=NULL,reset=NULL,job=0',
                       (info.mac, info.name.strip(), digest(value)))
        return {'token': value}

    @app.post('/admin/revoke/{mac}')
    def revoke(mac: str):
        with connect(True) as db:
            if not db.execute('UPDATE boards SET keyhash=NULL WHERE mac=?',(mac,)).rowcount:
                raise HTTPException(404)
            db.execute("UPDATE jobs SET state='cancelled',updated=? WHERE mac=? AND state IN ('queued','issued','trial')",
                       (int(time.time()), mac))
        return {'revoked': True}

    @app.get('/admin/fleet')
    def fleet():
        with connect() as db:
            rows = db.execute('SELECT mac,name,seen,mode,version,rssi,heap,uptime,reset,job,keyhash IS NULL AS revoked '
                              'FROM boards ORDER BY name,mac').fetchall()
            images = db.execute('SELECT sha,version,size FROM images ORDER BY version DESC').fetchall()
        return {'boards': list(map(dict, rows)), 'images':list(map(dict, images)), 'now':int(time.time())}

    @app.get('/admin/history/{mac}')
    def history(mac: str):
        with connect() as db:
            points = db.execute('SELECT ts,rssi,heap FROM samples WHERE mac=? ORDER BY ts DESC LIMIT 120',(mac,)).fetchall()
            jobs = db.execute('SELECT id,version,created,state,updated,sha FROM jobs JOIN images USING(sha) '
                              'WHERE mac=? ORDER BY id DESC LIMIT 25',(mac,)).fetchall()
        return {'points':list(map(dict,points[::-1])), 'jobs':list(map(dict,jobs))}

    def expire_orders(db, mac, now):
        db.execute("UPDATE jobs SET state='failed',updated=? WHERE mac=? AND state='queued' AND created<=?",
                   (now, mac, now - QUEUE_TTL))

    @app.post('/v1/check', response_class=PlainTextResponse)
    def check(info: Report, req: Request):
        now = int(time.time())
        with connect(True) as db:
            if device(db, req)['mac'] != info.mac:
                raise HTTPException(403, 'MAC incorreto')
            db.execute('UPDATE boards SET mode=:mode,seen=:now,version=:version,rssi=:rssi,heap=:heap,'
                       'uptime=:uptime,reset=:reset,job=:job WHERE mac=:mac', dict(info.model_dump(),now=now))
            db.execute('INSERT INTO samples VALUES(?,?,?,?)', (info.mac,now,info.rssi,info.heap))
            db.execute('DELETE FROM samples WHERE mac=? AND ts<?',(info.mac,now-86400))
            expire_orders(db, info.mac, now)
            row = db.execute("SELECT id,state,sha,version,size FROM jobs JOIN images USING(sha) "
                             "WHERE mac=? AND state IN ('queued','issued','trial')",(info.mac,)).fetchone()
            if info.mode == 'trial' and not (
                    row and row['state'] in ('issued', 'trial') and row['id'] == info.job
                    and row['version'] == info.version):
                # Never convert an unrecognised trial into a successful first boot.
                return PlainTextResponse('Ordem de teste incompatível', status_code=409)
            if not row:
                return '0'
            jid = row['id']
            if row['state'] == 'queued' and info.job < jid:
                if info.mode == 'recovery' or info.version < row['version']:
                    return f"{jid} {row['version']} {row['size']} {row['sha']}"
            state = 'failed'
            if info.job == jid and row['state'] != 'queued' and info.version == row['version']:
                if info.mode == 'trial':
                    state = 'trial'
                if info.mode == 'app':
                    state = 'confirmed'
            db.execute('UPDATE jobs SET state=?,updated=? WHERE id=?',(state,now,jid))
            return '0'

    @app.get('/v1/image/{job}')
    def image(job: int, req: Request):
        with connect(True) as db:
            board = device(db,req)
            expire_orders(db, board['mac'], int(time.time()))
            row = db.execute('SELECT state,bin FROM jobs JOIN images USING(sha) WHERE id=? AND mac=?',
                             (job,board['mac'])).fetchone()
            if not row:
                raise HTTPException(404)
            if board['mode'] != 'recovery' or row['state'] != 'queued' or job <= board['job']:
                return PlainTextResponse('Ordem indisponível', status_code=409)
            db.execute("UPDATE jobs SET state='issued',updated=? WHERE id=?",(int(time.time()),job))
        return Response(row['bin'], media_type='application/octet-stream')

    @app.post('/admin/images')
    async def upload(req: Request):
        from starlette.concurrency import run_in_threadpool
        payload = await req.body()
        version = await run_in_threadpool(verify_image, payload, public_key)
        sha = hashlib.sha256(payload).hexdigest()
        with connect(True) as db:
            db.execute('INSERT OR IGNORE INTO images VALUES(?,?,?,?)',(sha,version,len(payload),payload))
        return {'sha':sha,'version':version,'size':len(payload)}

    @app.post('/admin/jobs')
    def queue(order: Order):
        now = int(time.time())
        with connect(True) as db:
            b = db.execute('SELECT * FROM boards WHERE mac=? AND keyhash IS NOT NULL',(order.mac,)).fetchone()
            img = db.execute('SELECT version FROM images WHERE sha=?',(order.sha,)).fetchone()
            if not img or not b:
                raise HTTPException(404)
            if not b['seen'] or b['seen'] < now-60 or b['mode'] == 'trial':
                raise HTTPException(409, 'Aguarde contato de uma placa disponível')
            if b['mode'] == 'app' and b['version'] >= img['version']:
                raise HTTPException(409, 'A versão deve ser maior que a instalada')
            expire_orders(db, order.mac, now)
            try:
                job = db.execute("INSERT INTO jobs(mac,sha,created,state,updated) VALUES(?,?,?,'queued',?)",
                                 (order.mac,order.sha,now,now)).lastrowid
            except sqlite3.IntegrityError as exc:
                raise HTTPException(409,'Ordem em andamento') from exc
            if job <= b['job'] or job > 4294967295:
                raise HTTPException(409, 'Contador de ordens incompatível; restaurar base do hub')
        return {'id':job}

    @app.post('/admin/cancel/{job}')
    def cancel(job: int):
        with connect(True) as db:
            if not db.execute("UPDATE jobs SET state='cancelled',updated=? WHERE id=? AND state='queued'",
                              (int(time.time()),job)).rowcount:
                raise HTTPException(409,'Só é possível cancelar uma ordem ainda não entregue')
        return {'cancelled':True}

    return app


def production():
    keys = Path.home()/'.config/mino-ota'
    return create_app(Path.home()/'.local/share/mino-ota/data', (keys/'admin.token').read_text().strip(),
                      keys/'release.pem')