"""Run the original ALO-RE T01–T15 matrix and 100-move browser benchmark."""
import argparse
import json
from pathlib import Path
import shutil
import statistics
import subprocess
import sys
from tempfile import TemporaryDirectory
import time

from playwright.sync_api import sync_playwright
from m04_process import ROOT, Server


def view(page):
    return page.evaluate("""() => Object.fromEntries([...cells].flatMap(([tile, el]) => {
      const pawn = el.querySelector('.pawn');
      return pawn ? [[pawn.dataset.player, tile]] : [];
    }))""")


def converge(pages, expected):
    for page in pages:
        page.wait_for_function("""expected => ready && !pending &&
          document.querySelectorAll('.pawn').length === Object.keys(expected).length &&
          Object.entries(expected).every(([id,xy]) =>
            cells.get(xy).querySelector('.pawn')?.dataset.player === id)""", arg=expected)
        assert view(page) == expected


def check_layout(page):
    assert page.evaluate("""() => {
      const rects = [...document.querySelectorAll('h1,#status,#board,#legend,button,small')]
        .map(e=>e.getBoundingClientRect());
      return rects.every((r,i)=>r.top>=0 && r.left>=0 && r.bottom<=innerHeight && r.right<=innerWidth &&
        rects.slice(i+1).every(s=>s.right<=r.left || s.left>=r.right || s.top>=r.bottom || s.bottom<=r.top))
        && document.querySelector('.me') && document.querySelectorAll('.pawn').length===2;
    }""")


def measure(pages, ids):
    a, b = pages
    for page in pages:
        page.evaluate("""() => {
          window.rendered = {};
          new MutationObserver(() => {
            const r = rev;
            requestAnimationFrame(()=>requestAnimationFrame(()=>{
              rendered[r]=performance.timeOrigin+performance.now();
            }));
          }).observe(board,{attributes:true,attributeFilter:['data-rev']});
        }""")
    samples = []
    for i in range(100):
        actor = pages[i % 2]
        direction = 'S' if i % 4 < 2 else 'N'
        revision, start = actor.evaluate("""dir => {
            const start = performance.timeOrigin+performance.now();
            step(dir);
            return [rev+1, start];
        }""", direction)
        times = []
        for page in pages:
            page.wait_for_function("r => !!rendered[r] && !pending", arg=revision)
            times.append(page.evaluate('r => rendered[r]', revision) - start)
        expected = {ids[0]: '2,'+str(2 if i%4 in (0,1) else 1),
                    ids[1]: '4,'+str(2 if i%4 in (1,2) else 1)}
        assert view(a) == view(b) == expected
        samples.append(max(times))
    return samples


def verify(browser, server, evidence):
    pages = []
    for w,h in ((360,740),(1280,720)):
        page = browser.new_context(viewport={'width':w,'height':h}).new_page()
        page.set_default_timeout(10000)
        page.goto(server.url)
        page.wait_for_function('() => ready')
        pages.append(page)
    a,b = pages
    ids = one,two = [p.evaluate('player') for p in pages]
    assert one != two
    converge(pages, {one:'1,1', two:'5,1'})
    for p in pages:
        check_layout(p)
        if evidence:
            p.screenshot(path=str(evidence / f"yard-{p.viewport_size['width']}.png"))
    a.keyboard.press('ArrowRight')
    converge(pages,{one:'2,1',two:'5,1'})
    a.keyboard.press('ArrowUp')
    a.wait_for_function("() => !pending && statusBox.textContent==='Blocked'")
    b.click('[data-dir=W]')
    baseline = {one:'2,1', two:'4,1'}
    converge(pages, baseline)
    when = time.time()*1000 + 300
    for page, direction in zip(pages, ('E','W')):
        page.evaluate("([dir,t]) => setTimeout(()=>step(dir),t-Date.now())", [direction,when])
    for page in pages:
        page.wait_for_function("() => [...cells.get('3,1').children].some(e=>e.dataset.player)")
    winner = next(i for i,pid in enumerate(ids) if view(a)[pid]=='3,1')
    pages[1-winner].wait_for_function("() => !pending && statusBox.textContent==='Occupied'")
    converge(pages, {**baseline, ids[winner]:'3,1'})
    pages[winner].evaluate('dir=>step(dir)', ('W','E')[winner])
    converge(pages, baseline)
    print('T01, T03, T07, T15 passed in Chromium. Race winner', 'AB'[winner], flush=True)

    old = a.evaluate('scene')
    # Deliberately lose the result and snapshot after the SQLite commit.
    a.evaluate("""() => {
      const socket=ws, previous=socket.onmessage;
      socket.onmessage=e=>{
        if (JSON.parse(e.data).kind==='result') {
          socket.onmessage=null;
          socket.close();
        } else previous(e);
      };
      step('S');
    }""")
    a.wait_for_function('old => ready && scene!==old', arg=old)
    resumed = {one:'2,2', two:'4,1'}
    converge(pages, resumed)
    a.evaluate("old=>receive({kind:'snapshot',scene:old,rev:9999,players:{}})",old)
    converge(pages, resumed)
    print('T08, T09 dropped reply, reconnect and stale snapshot passed.', flush=True)
    scenes = [p.evaluate('scene') for p in pages]
    server.stop()
    for p in pages:
        p.wait_for_function('() => !ready')
    reached = server.start()
    for p,scene in zip(pages,scenes):
        p.wait_for_function("old=>ready && scene!==old && board.querySelectorAll('.pawn').length===2",arg=scene)
    converge(pages, resumed)
    recovery = time.monotonic()-reached
    a.keyboard.press('ArrowUp')
    converge(pages, baseline)
    samples = measure(pages, ids)
    peak = a.request.get(server.url+'metrics').json()['peak']
    report = dict(moves=len(samples), median_ms=round(statistics.median(samples),1),
                  p95_ms=round(sorted(samples)[94],1), peak_queue=peak,
                  recovery_s=round(recovery,3))
    print('T12 process restart and alternating moves passed.', json.dumps(report), flush=True)
    if evidence:
        report['slower_view_ms'] = [round(n,2) for n in samples]
        (evidence/'yard-results.json').write_text(json.dumps(report,indent=2))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--evidence', type=Path)
    args = parser.parse_args()
    if args.evidence:
        args.evidence.mkdir(parents=True, exist_ok=True)
    subprocess.run([sys.executable,'-m','unittest','discover','-s','tests','-p','test_yard.py','-v'],
                   cwd=ROOT, check=True)
    with TemporaryDirectory() as folder, sync_playwright() as pw:
        server = Server('tests/yard_server.py', Path(folder)/'yard.sqlite3')
        try:
            server.start()
            browser = pw.chromium.launch(executable_path=shutil.which('chromium'))
            verify(browser, server, args.evidence)
            browser.close()
        finally:
            server.stop()
    print('T01–T15 passed.')
