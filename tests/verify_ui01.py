"""Exercise the read-only UI01 inspector with the reference English client."""
import argparse
from pathlib import Path
import shutil
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from playwright.sync_api import sync_playwright

from m04_process import Server


def check_access(url):
    for path, headers, expected in [
        ('catalog', {'Origin': 'https://example.invalid'}, 403),
        ('catalog', {'Host': 'example.invalid'}, 403),
        ('run.py', {}, 404), ('ws', {}, 404), ('art/999999', {}, 404),
    ]:
        try:
            with urlopen(Request(url + path, headers=headers), timeout=5):
                raise AssertionError('Unexpected access to ' + path)
        except HTTPError as error:
            assert error.code == expected, (path, error.code)


def ready(page, key):
    page.wait_for_selector(f'#stage[data-window="{key}"][aria-busy="false"]')
    assert not page.locator('#error').is_visible()


def character_shape(page, scale):
    page.click(f'[data-zoom="{scale}"]')
    canvas = page.locator('#canvas')
    box = canvas.bounding_box()
    stage = page.locator('#stage').bounding_box()
    for axis, dim, size in [('x', 'width', 494), ('y', 'height', 298)]:
        assert box[dim] == size * scale, box
        assert stage[axis] <= box[axis] <= stage[axis] + stage[dim] - box[dim], (stage, box)
    assert 'wnd02.xml' in page.inner_text('#meta') and '25 visible' in page.inner_text('#meta')
    assert page.inner_text('#coverage') == '27 shapes · 0 unresolved'
    page.select_option('#control', '2567')

    def pixels():
        return canvas.evaluate('c => Array.from(c.getContext("2d").getImageData(46,35,37,17).data)')

    frames = {}
    for state, suffix in [('normal', 'n'), ('focus', 'f'), ('down', 'd'), ('disable', 'n')]:
        page.click(f'[data-state="{state}"]')
        assert f'btn129_{suffix}.shp' in page.inner_text('#asset')
        frames[state] = bytes(pixels())
        assert any(frames[state][3::4])
    assert len(set(frames.values())) == 3
    assert frames['normal'] == frames['disable'] and 'uses normal' in page.inner_text('#asset')
    page.check('#bounds')
    assert bytes(pixels()) != frames['normal']
    page.uncheck('#bounds')
    assert bytes(pixels()) == frames['normal']
    for x, y, key in [(107, 43, '2568'), (432, 282, '2577'), (64, 43, '2567')]:
        page.mouse.click(box['x'] + x * scale, box['y'] + y * scale)
        assert page.input_value('#control') == key, (scale, key)
    print(f'{scale:.0%} · {box["width"]} x {box["height"]} · states, bounds and nested clicks passed')


def verify(url):
    check_access(url)
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=shutil.which('chromium'))
        print('Chromium', browser.version)
        page = browser.new_page(viewport=dict(width=1380, height=930))
        errors = []
        page.on('pageerror', lambda e: errors.append(str(e)))
        page.on('websocket', lambda ws: errors.append(ws.url))
        page.on('requestfailed', lambda req: errors.append(req.url))
        page.on('request', lambda req: None if req.url.startswith(url) else errors.append(req.url))
        page.on('response', lambda r: None if r.ok else errors.append((r.url, r.status)))
        page.goto(url)
        ready(page, '2566')
        keys = page.locator('.entry').evaluate_all('buttons => buttons.map(b => b.dataset.id)')
        assert len(keys) == 12 and '2529' in keys and '158' in keys
        for scale in (1, 1.5):
            for key in keys:
                page.click(f'.entry[data-id="{key}"]')
                ready(page, key)
                if key == '2566':
                    character_shape(page, scale)
                coverage = page.inner_text('#coverage')
                assert not coverage.startswith('0 shapes'), (key, coverage)
                if key not in ('50010', '14500'):
                    assert coverage.endswith('· 0 unresolved'), (key, coverage)
                assert page.locator('#canvas').evaluate(
                    'c => c.getBoundingClientRect().width === c.width * ' + str(scale))
            print(f'{scale:.0%} · all {len(keys)} featured layouts loaded')
        page.fill('#filter', '2565')
        page.click('.entry[data-id="2565"]')
        ready(page, '2565')
        page.click('#sources')
        inventory = page.inner_text('#inventory').lower()
        for label in ('setting/eng/wnd02.xml', 'update25.pak', 'font/eng12.fnt',
                      'font/eng16.fnt', 'unresolved first-frame paths'):
            assert label in inventory, label
        assert not errors, errors
        browser.close()


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--client', type=Path, required=True)
    args = parser.parse_args()
    server = Server('ui_preview.py', None, '--client', str(args.client.resolve()))
    try:
        server.start()
        verify(server.url)
    finally:
        server.stop()
    print('UI01 passed. Local preview only, no game session.')
