"""Exercise timed movement and a contested Lyceum tile on an empty server."""
import argparse
import shutil
from account_helper import test_server
import time

from playwright.sync_api import sync_playwright

from verify_m01 import run_pair
from verify_m02 import check_city, position, wait_position


def race(a, b, ids):
    pages = (a, b)
    starts = [position(page, eid) for page, (eid, _) in zip(pages, ids)]
    (x1, y), (x2, y2) = starts
    assert y == y2 and x2 - x1 == 10, starts
    goal = [(x1 + x2) // 2, y]
    for page in pages:
        page.evaluate("""async () => {
          const { al, mandar } = await import('/js/network.js');
          const { E } = await import('/js/state.js');
          const { irA } = await import('/js/scene.js');
          window.logMove = [];
          for (const t of ['mueve', 'pos', 'notice']) al(t, m => {
            logMove.push({t, id: m.id, text: m.text, end: m.settled, at: Date.now()});
          });
          window.raceTo = (xy, when) => setTimeout(() => {
            logMove.push({t:'sent', at: Date.now()});
            irA(...xy);
          }, when - Date.now());
          window.attempt = xy => mandar({t:'mover', ruta:[xy]});
          window.wall = () => {
            const m = E.mapa, p = E.ents.get(E.yo);
            for (let r=1; r<50; r++) {
              for (let x=p.x-r; x<=p.x+r; x++) for (let y=p.y-r; y<=p.y+r; y++) {
                if (m.paso[y*m.ancho+x] & 3) return [x,y];
              }
            }
          };
        }""")
    # Schedule both real REMAO pathfinders for one wall-clock instant.
    when = int(time.time() * 1000) + 650
    for page in pages:
        page.evaluate("args => raceTo(...args)", [goal, when])
    for page in pages:
        page.wait_for_function("() => logMove.some(m => m.t==='mueve')", timeout=10000)
    moving = a.evaluate("() => logMove.find(m => m.t==='mueve').id")
    winner = [eid for eid, _ in ids].index(moving)
    loser = 1 - winner
    for page in pages:
        page.wait_for_function("""id => logMove.some(m => m.id === id && m.end)""",
                               arg=moving, timeout=10000)
        wait_position(page, moving, goal)
        wait_position(page, ids[loser][0], starts[loser])
        recorded = page.evaluate('logMove')
        assert [m['id'] for m in recorded if m['t'] == 'mueve'] == [moving], recorded
    log = pages[winner].evaluate('logMove')
    elapsed = next(m['at'] for m in log if m.get('end')) - next(m['at'] for m in log if m['t'] == 'sent')
    # 5 tiles at 6 tiles/s. Include loopback latency and Windows timer resolution.
    assert 810 <= elapsed < 5000, (elapsed, log)
    assert pages[loser].evaluate("logMove.some(m => m.text?.includes('Another player'))")
    print(f"{ids[winner][1]} won {goal} in {elapsed} ms. Both browsers agree.", flush=True)

    for tile, reason in [(goal, 'Another player'), (pages[loser].evaluate('wall()'), 'blocked')]:
        assert tile is not None
        pages[loser].evaluate('xy => { logMove.length = 0; attempt(xy); }', tile)
        pages[loser].wait_for_function('text => logMove.some(m => m.text?.includes(text))',
                                       arg=reason, timeout=5000)
        assert not pages[loser].evaluate("logMove.some(m => m.t==='mueve')")
        for page in pages:
            assert position(page, ids[loser][0]) == starts[loser]
            assert position(page, moving) == goal
    print('Occupied tile and blocked ground rejected without moving either player.', flush=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--port', type=int, default=8095)
    parser.add_argument('--client', help='Start an isolated temporary server with this client')
    args = parser.parse_args()
    with test_server(args) as (url, db), sync_playwright() as playwright:
        browser = playwright.chromium.launch(executable_path=shutil.which('chromium'))
        run_pair(browser, url, db, lambda a, b: check_city(a, b, race))
        browser.close()
    print('M03 browser verification passed.')
