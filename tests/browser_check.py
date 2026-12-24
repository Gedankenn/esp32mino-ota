"""Isolated interactive QA. Never points at the installed service."""
import secrets
import socket
import sys
import tempfile
import threading
from pathlib import Path

import httpx2
import uvicorn
from playwright.sync_api import sync_playwright
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from hub.server import create_app

with tempfile.TemporaryDirectory() as tmp, sync_playwright() as p:
    key = secrets.token_hex(32)
    app = create_app(Path(tmp),key,Path.home()/'.config/mino-ota/release.pem')
    sock = socket.socket()
    sock.bind(('127.0.0.1',0))
    origin = f'http://127.0.0.1:{sock.getsockname()[1]}'
    uv = uvicorn.Server(uvicorn.Config(app,log_level='error'))
    thread = threading.Thread(target=uv.run,kwargs={'sockets':[sock]},daemon=True)
    thread.start()
    browser = p.chromium.launch(executable_path='/usr/sbin/chromium',args=['--disable-dev-shm-usage'])
    page = browser.new_page(viewport={'width':1440,'height':900})
    page.set_default_timeout(6000)
    shots=ROOT/'.impeccable/review'
    shots.mkdir(parents=True,exist_ok=True)
    errors = []
    page.on('pageerror', lambda err: errors.append(str(err)))
    assert page.goto(origin).status == 200
    assert page.locator('header').inner_text().upper().find('STELLA//CORP') >= 0
    assert page.evaluate("async()=> (await document.fonts.load('900 36px Archivo')).length>0")
    for width in [320,390,760,761,980,1440]:
        page.set_viewport_size({'width':width,'height':850})
        assert page.evaluate('document.documentElement.scrollWidth<=innerWidth'),width
    page.click('#enter')
    page.get_by_text('Informe a chave de administrador.',exact=True).wait_for()
    page.fill('#key',secrets.token_hex(32))
    page.click('#enter')
    page.get_by_text('Chave inválida.',exact=False).wait_for()
    page.fill('#key',key)
    page.click('#enter')
    page.wait_for_selector('#empty:visible')
    page.click('#add')
    page.fill('#name','Bancada C3')
    page.fill('#mac','0200000000c3')
    page.click('#save')
    page.wait_for_selector('#issued:visible')
    board = page.input_value('#issued')
    assert len(board)==64
    page.click('#close')
    for i,level in enumerate([-55,-53,-54,-51,-54,-52,-52,-49,-50,-54,-56,-53,-52,-53,-51,-49,-51,-52,-52,-49,-48,-50,-47,-48]):
        res = httpx2.post(origin+'/v1/check',headers={'Authorization':'Bearer '+board},json=dict(
            mac='0200000000c3',mode='recovery',uptime=20+i,heap=56000,reset=1,rssi=level,job=0,version=1))
        assert res.status_code==200 and res.text=='0'
    page.click('#refresh')
    page.locator('#boards button').first.click()
    page.wait_for_selector('#plot polyline')
    page.wait_for_selector('#rssi:visible')
    assert '-48' in page.inner_text('#rssi')
    page.set_input_files('#file',ROOT/'build/mino-app-v2.bin')
    page.click('#verify')
    page.wait_for_selector('#deploy:enabled')
    page.evaluate('document.activeElement.blur()')
    page.screenshot(path=str(shots/'preflight.png'),full_page=True)
    page.click('#deploy')
    page.wait_for_selector('#approve:visible')
    page.click('#approve')
    page.get_by_text('Na fila',exact=True).first.wait_for()
    for width in [320,390,760,761,980,1280,1440]:
        page.set_viewport_size({'width':width,'height':900})
        assert page.evaluate('document.documentElement.scrollWidth<=innerWidth')
        page.screenshot(path=str(ROOT/f'.impeccable/review/fleet-{width}.png'),full_page=True)
    page.click('#cancel')
    page.get_by_text('Cancelada',exact=True).first.wait_for()
    page.click('#revoke')
    page.click('#back')
    page.click('#revoke')
    page.click('#approve')
    page.get_by_text('Revogada',exact=True).first.wait_for()
    page.click('#logout')
    page.wait_for_selector('#key:visible')
    assert not errors,errors
    browser.close()
    uv.should_exit=True
    thread.join(timeout=5)
    print('Isolated browser: registration, telemetry, signed upload, confirm, cancel, logout OK')