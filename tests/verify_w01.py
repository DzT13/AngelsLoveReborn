"""Replay the W01 Windows asset requests in Chromium, then run the full tutorial."""
import argparse
import asyncio
from pathlib import Path
import platform
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory

from aiohttp import web
from playwright.async_api import async_playwright

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import run
from setup_local import ROOT


# Pairs share a final cache key. The two cursor aliases also resolve to one key.
ASSETS = [
    ('cursor/c06_1', ''),
    ('cursor/c06_2', ''),
    ('objeto/7239', ''),
    ('sprite/1001/wait', '0xf60425,0x9492,160'),
    ('sprite/30131/wait', '0xa0a22,0x9cd3,160,m'),
    ('sprite/40207/wait', '0xfbf506,0,160,m'),
    ('sprite/40044/wait', '0x838,0xae7c,148'),
    ('sprite/40066/wait', '0x20,0x3398,2;0xf4f020,0xed61,160,m'),
]

CHECK = """async assets => {
  async function get(url) {
    const response = await fetch(url, {cache: 'no-store'});
    if (!response.ok) throw Error(url + ' HTTP ' + response.status);
    return response;
  }
  await Promise.all(assets.map(async ([name, tint]) => {
    const url = ext => '/api/' + name + '.' + ext + (tint ? '?t=' + encodeURIComponent(tint) : '');
    const [png, json] = await Promise.all([get(url('png')), get(url('json'))]);
    const bitmap = await createImageBitmap(await png.blob());
    const meta = await json.json();
    if (!bitmap.width || !bitmap.height || bitmap.width !== meta.ancho || bitmap.height !== meta.alto)
      throw Error('Image and metadata disagree for ' + name);
    bitmap.close();
  }));
}"""


async def check_images(cache, root, port):
    async with async_playwright() as playwright:
        browser = await playwright.chromium.launch(executable_path=shutil.which('chromium'))
        page = await browser.new_page()
        await page.goto(f'http://127.0.0.1:{port}/api/mundo.json')
        for i in range(10):
            cache.directory = root / str(i)
            await page.evaluate(CHECK, ASSETS)
            files = {p: p.stat().st_mtime_ns for p in cache.directory.rglob('*') if p.is_file()}
            if len(files) < 14 or any(p.suffix == '.tmp' for p in files):
                raise RuntimeError('Incomplete cold cache or temporary file left behind')
            await page.evaluate(CHECK, ASSETS)
            if files != {p: p.stat().st_mtime_ns for p in cache.directory.rglob('*') if p.is_file()}:
                raise RuntimeError('A warm request rewrote the cache')
            print(f'Pair {i+1}/10 passed (cold and warm)', flush=True)
        await browser.close()


async def verify(port, root, callback_errors):
    def record_error(loop, context):
        callback_errors.append(context.get('message', 'asyncio callback error'))
        loop.default_exception_handler(context)

    asyncio.get_running_loop().set_exception_handler(record_error)
    import assets
    db = root / 'test.sqlite3'
    runner = web.AppRunner(run.application(port, db))
    await runner.setup()
    try:
        await web.TCPSite(runner, '127.0.0.1', port).start()
        # Windows Playwright needs Proactor subprocess support. Keep it on a
        # separate default loop while the HTTP listener uses a selector.
        await asyncio.to_thread(asyncio.run, check_images(assets._cacheado, root, port))
        assets._cacheado.directory = root / 'tutorial'
        await asyncio.to_thread(subprocess.run, [
            sys.executable, '-X', 'utf8', str(ROOT / 'tests/browser_smoke.py'), '--port', str(port), '--database', str(db)
        ], check=True)
    finally:
        await runner.cleanup()


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--client', type=Path, default=ROOT / 'AO-Client')
    parser.add_argument('--port', type=int, default=8095)
    args = parser.parse_args()
    print(platform.system(), platform.release(), 'Python', platform.python_version(), flush=True)
    home = run.prepare(args.client.expanduser().resolve())
    with TemporaryDirectory(dir=home, prefix='w01-') as temp:
        # Avoid a late Proactor accept attaching to a closed Windows server.
        errors = []
        asyncio.run(verify(args.port, Path(temp), errors), loop_factory=asyncio.SelectorEventLoop)
        if errors:
            raise RuntimeError(f'Asyncio callback failure during verification: {errors[0]}')
    print('W01 asset replay and tutorial passed.')
