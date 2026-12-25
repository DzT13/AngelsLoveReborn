"""Verify P01 in disposable Chromium profiles and a temporary account database."""
import argparse
from contextlib import closing
import hashlib
import secrets
import shutil
import sqlite3
from urllib.parse import urlsplit

from playwright.sync_api import sync_playwright

from account_helper import register, test_server
from verify_m01 import create, snapshot, wait_creator


def sign_in(page, user, password):
    page.fill('#username', user)
    page.fill('#password', password)
    page.click('#submitAccount')


def active(page, expected):
    page.wait_for_selector('#game[data-admission="active"]', state='attached')
    current = snapshot(page)
    for key in ('playerId', 'characterId', 'entity', 'roomId', 'name', 'phase', 'stage', 'stats'):
        assert current[key] == expected[key], key
    assert current['connectionId'] != expected['connectionId']


def denied_socket(page):
    assert page.evaluate("""() => new Promise(resolve => {
        const ws = new WebSocket('ws://' + location.host + '/ws');
        ws.onopen = () => { ws.close(); resolve(false); };
        ws.onerror = () => resolve(true);
    })""")


def verify(browser, url, db):
    errors = []

    def profile():
        page = browser.new_context().new_page()
        page.set_default_timeout(60000)
        page.on('pageerror', lambda e: errors.append(str(e)))
        page.goto(url)
        page.wait_for_selector('#credentials')
        return page

    a, b, other = profile(), profile(), profile()
    denied_socket(a)
    assert a.request.post(url + 'ws/account/register', data={}).status == 403
    first, password = register(a, db)
    second, _ = register(b, db)
    create(a, 'Aster', 'g')
    create(b, 'Beryl', 'b')
    one, two = snapshot(a), snapshot(b)
    assert one['names'] == ['Aster'] and two['names'] == ['Beryl']
    assert one['playerId'] != two['playerId'] and one['characterId'] != two['characterId']
    cookie, = a.context.cookies(url + 'ws')
    assert cookie['httpOnly'] and cookie['sameSite'] == 'Strict' and cookie['path'] == '/ws'
    assert a.request.get(url + 'ws/account/status').json() == {'username': first, 'legacy': False}
    assert a.request.get(url + 'ws/account/status?username=' + second).status == 400
    print('Anonymous play denied. Two accounts registered with separate private characters.', flush=True)

    # Send through the real authenticated transport, including extra identity fields.
    a.evaluate("""async target => {
        const { al, mandar } = await import('/js/network.js');
        window.rejected = 0;
        al('notice', m => { if (m.text.includes('Unsupported action')) window.rejected++; });
        mandar({ t:'read', character_id:target.characterId });
        mandar({ t:'action', choice:'talk', player_id:target.playerId });
        mandar({ t:'reset', character_id:target.characterId });
    }""", two)
    a.wait_for_function('window.rejected === 3', timeout=5000)
    assert snapshot(a) == one and snapshot(b) == two
    sign_in(other, first, 'wrong test password')
    other.wait_for_selector('#error:text("Incorrect")')
    assert snapshot(a) == one
    sign_in(other, first.upper(), password)
    active(other, one)
    a.wait_for_selector('#credentials', timeout=15000)
    denied_socket(a)
    assert not a.request.get(url + 'ws/account/status').json()['username']
    assert snapshot(b) == two
    print('Foreign reads, actions and resets denied. New login revoked the live session.', flush=True)

    old = snapshot(other)
    stale = other.context.cookies()
    other.click('#logout')
    other.wait_for_selector('#credentials')
    other.context.add_cookies(stale)
    denied_socket(other)
    sign_in(a, first, password)
    active(a, old)
    assert snapshot(b) == two
    with closing(sqlite3.connect(db)) as conn:
        saved = conn.execute('SELECT player,room,x,y,data FROM checkpoints WHERE player=?',
                             (int(one['playerId']),)).fetchone()
        a.once('dialog', lambda dialog: dialog.accept())
        a.click('#restart')
        wait_creator(a)
        assert snapshot(b) == two
        assert conn.execute('SELECT player FROM checkpoints').fetchall() == [(int(two['playerId']),)]
        # Reuse the discarded checkpoint as a pre-P01 fixture, owned by a legacy cookie.
        legacy = secrets.token_urlsafe(32)
        digest = hashlib.sha256(legacy.encode()).hexdigest()
        with conn:
            conn.execute('INSERT INTO checkpoints VALUES (?,?,?,?,?,?)', (digest, *saved))
    print('Logged-out cookie rejected. Returning player recovered and reset only their own slot.', flush=True)

    imported = profile()
    imported.context.add_cookies([dict(name=f'alr_player_{urlsplit(url).port}', value=legacy,
                                       domain='127.0.0.1', path='/ws', httpOnly=True, sameSite='Strict')])
    imported.reload()
    denied_socket(imported)
    imported.wait_for_selector('#accountHint:text("Local character found")')
    register(imported, db, transfer=True)
    active(imported, one)
    assert not any(c['name'].startswith('alr_player_') for c in imported.context.cookies())
    assert snapshot(b) == two
    assert not errors, errors
    print('Opt-in M04 import restored the character and retired the old cookie.', flush=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--client', required=True)
    with test_server(parser.parse_args()) as (url, db), sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=shutil.which('chromium'))
        verify(browser, url, db)
        browser.close()
    print('P01 account and ownership verification passed.')
