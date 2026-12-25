"""Run against a fresh local instance. Uses optional Playwright and a local Chromium."""
import argparse
import shutil
from account_helper import register

from playwright.sync_api import sync_playwright

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('--port', type=int, default=8095)
parser.add_argument('--database', help='Disposable test server database for automatic invitations')
args = parser.parse_args()
with sync_playwright() as playwright:
    browser = playwright.chromium.launch(executable_path=shutil.which('chromium'))
    page = browser.new_page(viewport={'width': 1100, 'height': 750})
    page.set_default_timeout(90000)
    errors = []
    page.on('pageerror', lambda exc: errors.append(str(exc)))
    page.on('requestfailed', lambda r: errors.append((r.failure, r.url)))
    page.on('response', lambda r: errors.append((r.status, r.url)) if r.status >= 400 else None)
    page.on('console', lambda m: errors.append(m.text) if m.type == 'error' else None)
    page.goto(f'http://127.0.0.1:{args.port}/')
    register(page, args.database)
    page.wait_for_function("!document.querySelector('#enter').disabled || !document.querySelector('#game').hidden")
    assert page.locator('#start').is_visible(), 'Use an empty test session.'
    page.fill('#name', 'Celeste')
    page.select_option('#body', 'g')
    page.select_option('#hair', '2')
    page.wait_for_function("""() => {
      const c = document.getElementById('hero');
      return c.getContext('2d').getImageData(0,0,c.width,c.height).data.some(x => x);
    }""")
    page.click('#enter')
    stages = []
    for _ in range(60):
        page.wait_for_selector('#game:not([hidden])[data-stage]', state='attached')
        stage = int(page.get_attribute('#game', 'data-stage'))
        phase = page.get_attribute('#game', 'data-phase')
        if not stages or stages[-1] != stage:
            stages.append(stage)
            page.wait_for_function("""async stage => {
              const { E } = await import('/js/state.js');
              return E.mapa?.id === stage && E.mapa.suelo && E.ents.has(E.yo);
            }""", arg=stage)
            page.wait_for_timeout(900)
            page.wait_for_function("""async () => {
              const { CARGA } = await import('/js/graphics.js');
              return CARGA.pend === 0 && performance.now() - CARGA.ultimo > 700;
            }""")
            failures = page.evaluate("async () => (await import('/js/graphics.js')).CARGA.fallos")
            assert failures == 0, f'{failures} failed graphics on stage {stage}'
            print(page.inner_text('#location'), page.inner_text('#vitals'), flush=True)
        if phase == 'done':
            break
        button = page.locator('#choices button').first.element_handle()
        button.click()
        button.wait_for_element_state('hidden')
    assert stages == [51, 57, 41] and phase == 'done', (stages, phase)
    assert not errors, errors[:10]
    browser.close()
