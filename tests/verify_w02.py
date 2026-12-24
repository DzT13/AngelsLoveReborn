"""Run from the browser machine against a fresh Lantern Yard server."""
import argparse
import json
from pathlib import Path
import shutil
from urllib.parse import urlsplit

from playwright.sync_api import sync_playwright

fixture = Path(__file__).resolve().parents[1] / 'fixtures/lantern-yard.json'
parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('--url', default='http://127.0.0.1:8096')
args = parser.parse_args()
base = args.url.rstrip('/')
source = json.loads(fixture.read_text(encoding='utf-8'))
revision = source['revision']


def check(browser, width):
    page = browser.new_page(viewport={'width': width, 'height': 780})
    page.set_default_timeout(15000)
    errors, requests = [], []
    page.on('pageerror', lambda e: errors.append(str(e)))
    page.on('requestfailed', lambda r: errors.append(r.url))
    page.on('request', lambda r: requests.append((r.method, r.url, r.post_data)))
    page.goto(base + '/')
    page.wait_for_selector('#file:enabled')
    ready = round(page.evaluate('performance.now()'))
    assert page.locator('#map').is_hidden()
    for data in ({**source, 'revision': 'obsolete'}, {**source, 'fox': []}):
        page.locator('#file').set_input_files({
            'name': 'invalid.json', 'mimeType': 'application/json', 'buffer': json.dumps(data).encode()
        })
        page.wait_for_function("document.querySelector('#message').textContent.includes('mismatch') && !document.querySelector('#file').disabled")
        assert page.locator('#map').is_hidden()
    assert not any(method == 'POST' for method, _, _ in requests)
    denied = page.request.post(base + '/enter', headers={'Origin': base}, data={'revision': 'obsolete'})
    assert denied.status == 409 and 'tile' not in denied.json()
    assert page.request.get(base + '/fixtures/lantern-yard.json').status == 404

    page.locator('#file').set_input_files(str(fixture))
    page.wait_for_selector('#map:visible')
    assert page.inner_text('#tile') == 'Server tile 7, 4'
    timing = page.inner_text('#timing')
    # Compare just the fox pixels, excluding water and animated lanterns.
    poses = []
    for pose in ('0', '1'):
        page.wait_for_selector(f'#map[data-pose="{pose}"]')
        poses.append(page.evaluate("""() => Array.from(document.querySelector('#map')
            .getContext('2d').getImageData(224, 126, 32, 28).data)"""))
    assert poses[0] != poses[1]
    for key, position in [('Up', '7, 3'), ('Up', '7, 2'), ('Up', '7, 2'),
                          ('Down', '7, 3'), ('Down', '7, 4')]:
        with page.expect_response(base + '/step') as incoming:
            page.get_by_role('button', name=key).click()
        result = incoming.value.json()
        assert ', '.join(map(str, result['tile'])) == position
        page.wait_for_function("p => document.querySelector('#tile').textContent.endsWith(p)", arg=position)
        if result['blocked']:
            page.wait_for_selector('#hint:text("Path blocked")')
    assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
    assert not errors, errors
    for method, url, body in requests:
        path = urlsplit(url).path
        assert url == base + path, url
        if method == 'GET':
            assert path in ('/', '/yard.js', '/yard.css', '/manifest') and not body
        else:
            assert method == 'POST' and path in ('/enter', '/step')
            data = json.loads(body)
            assert data.pop('revision') == revision
            if path == '/step':
                assert data.pop('direction') in ('up', 'down')
            assert not data, 'unexpected payload'
    print(f'{width}px · ready {ready} ms · {timing} · animation, movement and rejection passed')
    page.close()


with sync_playwright() as playwright:
    browser = playwright.chromium.launch(executable_path=shutil.which('chromium'))
    print('Chromium', browser.version)
    for width in (1280, 390, 1280):
        check(browser, width)
    browser.close()
