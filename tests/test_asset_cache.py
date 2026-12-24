"""Deterministic W01 checks using the pinned writer and a synthetic one-pixel image."""
from concurrent.futures import Future, ThreadPoolExecutor
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from threading import Barrier, Event
import unittest
from unittest.mock import Mock, patch

from asset_cache import ImageCache
from run import resource
from setup_local import ROOT


class ImageCacheTests(unittest.TestCase):
    def setUp(self):
        # Isolate imports so tutorial setup can mount the actual pack order later.
        self.enterContext(patch.dict(sys.modules))
        self.enterContext(patch.object(sys, 'path', [str(ROOT / 'deps/remao/server'), *sys.path]))
        import assets
        self.assets = assets
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.cache = ImageCache(self.root, assets.escribir_cache)
        self.enterContext(patch.object(assets, '_cacheado', self.cache))
        self.pixel = assets._png_bytes(1, 1, b'\0\0\0\xff')
        self.generate = Mock(return_value=(self.pixel, {'width': 1}))

    def test_aliased_cursor_png_and_json_share_one_render(self):
        joined = Event()

        class ObservedFuture(Future):
            def result(self, timeout=None):
                joined.set()
                return super().result(timeout=5)

        def decode(_):
            # Both requests must overlap. No scheduling sleeps.
            self.assertTrue(joined.wait(5), 'second request did not join the first')
            return dict(ancho=1, alto=1, ancla_x=0, ancla_y=0, rgba=b'\0\0\0\xff')

        with (patch('asset_cache.Future', ObservedFuture),
              patch.object(self.assets, 'existe', return_value=False),
              patch.object(self.assets, 'leer', return_value=b''),
              patch.object(self.assets._sp, 'tlhs', side_effect=decode) as render,
              ThreadPoolExecutor(2) as pool):
            image = pool.submit(resource, 'cursor/c06_1.png', None)
            metadata = pool.submit(resource, 'cursor/c06_2.json', None)
            self.assertEqual(image.result(timeout=6), self.pixel)
            self.assertEqual(metadata.result(timeout=6)['ancho'], 1)
            self.assertEqual(resource('cursor/c01_1.png', None), self.pixel)
            render.assert_called_once()
        self.assertEqual(len(list(self.root.rglob('*.png'))), 1)

    def test_unrelated_keys_generate_in_parallel(self):
        gate = Barrier(2, timeout=5)

        def generate():
            gate.wait()
            return self.generate()

        with ThreadPoolExecutor(2) as pool:
            tasks = [pool.submit(self.cache, key, generate) for key in ('a', 'b')]
            for task in tasks:
                self.assertEqual(task.result(timeout=6), self.generate.return_value)

    def test_temporary_denial_retries_only_blocked_write(self):
        replace = os.replace
        targets = []

        def deny_once(src, dst):
            targets.append(dst.suffix)
            if dst.suffix == '.png' and targets.count('.png') == 1:
                raise PermissionError('sharing violation')
            replace(src, dst)

        with patch('os.replace', side_effect=deny_once):
            self.assertEqual(self.cache('test', self.generate), self.generate.return_value)
        self.assertEqual(targets.count('.png'), 2)
        self.assertEqual(targets.count('.json'), 1)
        self.assertFalse(list(self.root.rglob('*.tmp')))
        self.assertEqual(self.cache('test', None), self.generate.return_value)
        self.generate.assert_called_once()

    def test_persistent_denial_cleans_up_and_allows_recovery(self):
        for suffix in ('.png', '.json'):
            with self.subTest(suffix=suffix):
                name = 'entry' + suffix[1:]
                denied = self.root / (name + suffix)
                old = b'broken'
                denied.write_bytes(old)
                if suffix == '.json':
                    (self.root / (name + '.png')).write_bytes(self.pixel)
                replace = os.replace

                def deny(src, dst):
                    if dst == denied:
                        raise PermissionError('access denied')
                    replace(src, dst)

                with (patch('os.replace', side_effect=deny) as writes,
                      patch('asset_cache.time.sleep') as sleep,
                      self.assertLogs(level='ERROR') as logs,
                      self.assertRaises(PermissionError)):
                    self.cache(name, self.generate)
                self.assertEqual(sum(c.args[1] == denied for c in writes.call_args_list), 4)
                self.assertEqual(sleep.call_count, 3)
                self.assertIn(denied.name, logs.output[0])
                self.assertEqual(denied.read_bytes(), old)
                self.assertFalse(list(self.root.rglob('*.tmp')))
                self.assertEqual(self.cache(name, self.generate), self.generate.return_value)
                self.assertEqual(self.cache(name, None), self.generate.return_value)

    def test_decoder_failure_is_not_retried_or_cached(self):
        decode = Mock(side_effect=PermissionError('source unavailable'))
        with self.assertRaisesRegex(PermissionError, 'source unavailable'):
            self.cache('item', decode)
        decode.assert_called_once()
        self.assertEqual(self.cache('item', self.generate), self.generate.return_value)
