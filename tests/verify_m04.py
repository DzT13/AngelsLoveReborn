"""Two real Lyceum clients, a failed commit and a hard server restart."""
import argparse
from contextlib import closing
from pathlib import Path
import shutil
import sqlite3
from tempfile import TemporaryDirectory
import time

from playwright.sync_api import sync_playwright

from account_helper import register
from m04_process import Server
from verify_m01 import graduate, snapshot, wait_creator
from verify_m02 import visible, position, wait_position


def rows(db):
    with closing(sqlite3.connect(db)) as conn:
        return conn.execute('SELECT player,room,x,y,data FROM checkpoints ORDER BY player').fetchall()


def move(page, destination):
    page.evaluate("""async xy => {
        const { al, mandar } = await import('/js/network.js');
        const { E } = await import('/js/state.js');
        window.landed = null;
        if (!window.observing) {
          al('pos', m => { if (m.id === E.yo && m.settled) window.landed = [m.x,m.y]; });
          window.observing = true;
        }
        mandar({ t:'mover', ruta:[xy] });
    }""", destination)
    page.wait_for_function('() => window.landed !== null', timeout=10000)
    return page.evaluate('window.landed')


def verify(browser, server, db):
    pages = [browser.new_context().new_page() for _ in range(2)]
    errors = []
    for page in pages:
        page.set_default_timeout(90000)
        page.on('pageerror', lambda error: errors.append(str(error)))
        page.goto(server.url)
        register(page, db)
    graduate(*pages)
    ids = [(snapshot(p)['entity'], snapshot(p)['name']) for p in pages]
    for p in pages:
        visible(p, ids)
    pages.sort(key=lambda p: position(p, snapshot(p)['entity'])[0])
    a, b = pages
    left, right = [snapshot(p)['entity'] for p in pages]
    height = a.evaluate("async () => (await import('/js/state.js')).E.mapa.alto")
    x, y = position(a, left)
    x2, _ = position(b, right)
    assert x2 - x == 3
    # Inject a genuine SQLite abort without adding fault controls to run.py.
    before = rows(db)
    assert len(before) == 2
    with closing(sqlite3.connect(db)) as conn:
        conn.execute("""CREATE TRIGGER fail_move BEFORE UPDATE OF x ON checkpoints
                        WHEN NEW.x != OLD.x BEGIN SELECT RAISE(ABORT, 'test failure'); END""")
    assert move(a, [x-2, y]) == [x, y]
    a.wait_for_selector('#toast:text("Save failed")')
    wait_position(b, left, [x, y])
    assert rows(db) == before
    with closing(sqlite3.connect(db)) as conn:
        conn.execute('DROP TRIGGER fail_move')
    print('Failed write rolled both views back. SQLite unchanged.', flush=True)

    assert move(a, [x-2, y]) == [x-2, y]
    assert move(b, [x2+2, y]) == [x2+2, y]
    assert move(a, [x2+2, y]) == [x-2, y]
    a.wait_for_selector('#toast:text("Another player")')
    locations = {left: [x-2, y], right: [x2+2, y]}
    committed = rows(db)
    expected = [snapshot(p) for p in pages]
    for p, state in zip(pages, expected):
        for eid, target in locations.items():
            wait_position(p, eid, target)
        assert state['phase'] == 'done' and '18 gold' in state['stats']
        assert any(player == int(state['playerId']) and room == int(state['roomId'])
                   and [tx, height-1-ty] == locations[state['entity']]
                   for player, room, tx, ty, _ in committed)
    print('Two committed Lyceum positions and occupied destination checked.', flush=True)
    for p in pages:
        p.evaluate("async () => { window.state04 = (await import('/js/state.js')).E; }")
    server.stop()
    for p in pages:
        p.wait_for_function("() => !state04.conectado")
    startup = time.monotonic()
    reachable = server.start()
    print(f'Cold process startup {reachable-startup:.3f}s.', flush=True)
    for p, old in zip(pages, expected):
        p.wait_for_function("""([scene, connection]) => {
          const E = state04;
          const d = document.getElementById('game').dataset;
          return E.conectado && d.connectionId !== connection && d.sceneId !== scene && d.admission === 'active' &&
            [...E.ents.values()].filter(e => e.tipo === 'jugador').length === 2;
        }""", arg=[old['sceneId'], old['connectionId']], timeout=60000)
    recovery = time.monotonic() - reachable
    for p, old in zip(pages, expected):
        visible(p, ids)
        new = snapshot(p)
        assert new['sceneId'] != old['sceneId'] and new['connectionId'] != old['connectionId']
        for key in ('playerId','characterId','entity','roomId','name','job','stats','phase','stage'):
            assert new[key] == old[key], key
        for eid, target in locations.items():
            wait_position(p, eid, target)
        print(new['name'], new['job'], new['stats'], locations[new['entity']], flush=True)
    assert rows(db) == committed
    print(f'Both profiles recovered in {recovery:.3f}s after HTTP became reachable.', flush=True)
    assert move(b, [x2+1, y]) == [x2+1, y]
    wait_position(a, right, [x2+1, y])
    a.once('dialog', lambda dialog: dialog.accept())
    a.click('#restart')
    wait_creator(a)
    assert len(rows(db)) == 1 and rows(db)[0][0] == int(expected[1]['playerId'])
    assert not errors, errors


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--client', required=True, type=Path)
    args = parser.parse_args()
    with TemporaryDirectory() as folder, sync_playwright() as pw:
        db = Path(folder) / 'test.sqlite3'
        server = Server('run.py', db, '--client', str(args.client.resolve()))
        try:
            server.start()
            browser = pw.chromium.launch(executable_path=shutil.which('chromium'))
            verify(browser, server, db)
            browser.close()
        finally:
            server.stop()
    print('M04 Lyceum restart verification passed.')
