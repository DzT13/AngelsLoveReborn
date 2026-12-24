"""Coordinate REMAO's paired PNG and JSON cache within one server process."""
from concurrent.futures import Future
import json
import logging
from threading import Lock
import time


class ImageCache:
    """Replacement for the pinned assets._cacheado hook, after path/alias resolution."""

    def __init__(self, directory, write):
        self.directory = directory
        self.write = write
        self._pending = {}
        self._lock = Lock()

    def __call__(self, name, generate):
        png = self.directory / (name + '.png')
        with self._lock:
            flight = self._pending.get(png)
            if flight is None:
                self._pending[png] = flight = Future()
                owner = True
            else:
                owner = False

        # Some object generators call back into the cache for another shape.
        # Never hold the registry lock during generation, I/O or a wait.
        if not owner:
            return flight.result()
        try:
            pair = self._load(png, generate)
            flight.set_result(pair)
            return pair
        except BaseException as exc:
            flight.set_exception(exc)
            raise
        finally:
            with self._lock:
                del self._pending[png]

    def _load(self, png, generate):
        meta = png.with_suffix('.json')
        valid_png = False
        try:
            data = png.read_bytes()
            valid_png = data.startswith(b'\x89PNG\r\n\x1a\n')
            if valid_png:
                return data, json.loads(meta.read_text(encoding='utf-8'))
        except (FileNotFoundError, ValueError):
            pass

        if generate is None:
            # REMAO also supports read-only lookups without source packs.
            raise KeyError(png.name)
        data, info = generate()
        entries = [(png, data), (meta, json.dumps(info))]
        # Replace the missing or invalid component last. A failed repair must
        # never leave a new image paired with stale, still-readable metadata.
        if not valid_png:
            entries.reverse()
        png.parent.mkdir(parents=True, exist_ok=True)
        for path, payload in entries:
            self._publish(path, payload)
        return data, info

    def _publish(self, path, payload):
        # REMAO's single-file writer uses a unique sibling temp, os.replace
        # and finally cleanup. Retry just the blocked file, never the decoder.
        for delay in (0.01, 0.03, 0.09, None):
            try:
                self.write(path, payload)
                return
            except PermissionError:
                if delay is None:
                    logging.error('Asset cache write denied after 4 attempts for %s', path.name)
                    raise
                time.sleep(delay)
