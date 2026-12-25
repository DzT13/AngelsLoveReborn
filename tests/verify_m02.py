"""Run two Chromium players against a fresh local server with an empty Lyceum."""
import argparse
import shutil
from account_helper import test_server

from playwright.sync_api import sync_playwright

from verify_m01 import graduate, resume, run_pair, snapshot, wait_creator


def visible(page, players):
    page.evaluate("async () => { window.state02 = (await import('/js/state.js')).E; }")
    page.wait_for_function("""expected => {
      const E = state02;
      const avatars = [...E.ents.values()].filter(e => e.tipo === 'jugador');
      return document.getElementById('game').dataset.admission === 'active' &&
        E.mapa?.id === 41 && avatars.length === expected.length &&
        expected.every(([id, name]) => {
          const e = E.ents.get(id);
          return e?.nombre === name && e.capas.length && e.caja && e.caja.x1 > e.caja.x0;
        });
    }""", arg=players)


def position(page, entity):
    return page.evaluate("""async id => {
      const e = (await import('/js/state.js')).E.ents.get(id);
      return [e.x, e.y];
    }""", entity)


def wait_position(page, entity, target):
    page.evaluate("async () => { window.state02 = (await import('/js/state.js')).E; }")
    page.wait_for_function("""([id, x, y]) => {
      const e = state02.ents.get(id);
      return e && !e.ruta.length && e.x === x && e.y === y;
    }""", arg=[entity, *target], timeout=10000)


def check_city(a, b, race=None):
    # Hold one map response. A browser still loading cannot see or be seen.
    held = []
    b.route('**/api/mapa/41.json', lambda route: held.append(route))
    graduate(a, b)
    a.wait_for_selector('#game[data-admission="active"]', state='attached')
    b.wait_for_selector('#game[data-admission="loading"]', state='attached')
    one, two = snapshot(a), snapshot(b)
    assert one['roomId'] == two['roomId'] and one['entity'] != two['entity']
    ids = [(one['entity'], 'Indigo'), (two['entity'], 'Jade')]
    visible(a, ids[:1])
    assert two['names'] == ['Jade'] and len(held) == 1
    held.pop().continue_()
    b.unroute('**/api/mapa/41.json')
    for page in (a, b):
        visible(page, ids)
        assert '18 gold' in snapshot(page)['stats']
    assert position(a, one['entity']) != position(a, two['entity'])
    print('Private palaces, delayed admission and both visible Lyceum avatars passed.', flush=True)

    # Observe an accepted route on the peer, then reload the mover mid-walk.
    for mover, peer, dx in ((a, b, -4), (b, a, 3)):
        before = snapshot(mover)
        eid = before['entity']
        x, y = position(mover, eid)
        target = [x + dx, y]
        mover.evaluate("async xy => (await import('/js/scene.js')).irA(...xy)", target)
        peer.wait_for_function("""async ([id, goal]) => {
          const e = (await import('/js/state.js')).E.ents.get(id);
          return e.ruta.some(([x,y]) => x === goal[0] && y === goal[1]);
        }""", arg=[eid, target], timeout=10000)
        resume(mover, before)
        for page in (mover, peer):
            visible(page, ids)
            wait_position(page, eid, target)
        print(before['name'], 'reconnected at', target, 'with both avatars visible.', flush=True)

    if race:
        race(a, b, ids)
    a.once('dialog', lambda dialog: dialog.accept())
    a.click('#restart')
    wait_creator(a)
    visible(b, ids[1:])
    assert snapshot(b)['job'] == 'Warrior'
    print('Restart removed only Indigo from the shared city.', flush=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--port', type=int, default=8095)
    parser.add_argument('--client', help='Start an isolated temporary server with this client')
    args = parser.parse_args()
    with test_server(args) as (url, db), sync_playwright() as playwright:
        browser = playwright.chromium.launch(executable_path=shutil.which('chromium'))
        run_pair(browser, url, db, check_city)
        browser.close()
    print('M02 browser verification passed.')
