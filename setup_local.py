"""Prepare a private instance. Never launch Preservation's network or patch services."""
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import sys

from asset_cache import ImageCache

ROOT = Path(__file__).resolve().parent
WEB = ROOT / 'deps/remao/game/web'
SOURCE = ROOT / 'deps/preservation'
LOCAL = ROOT / '.runtime'
STAGES = (51, 57, 41)
MAP_META = {}


def client_packs(client):
    """Shared AO1 precedence for game settings and the read-only UI viewer."""
    packs = [p for p in client.iterdir() if p.is_file() and
             re.fullmatch(r'(data1|update[0-9]*)\.pak', p.name, re.I)] if client.is_dir() else []
    by_name = {p.stem.lower(): p for p in packs}
    if not {'data1', 'update', 'update26'} <= by_name.keys():
        sys.exit('Point --client at the extracted AO1 folder containing data1.pak and the update packs.')
    names = sorted(by_name, key=lambda n: -1 if n == 'data1' else int(n[6:] or 1))
    return {name: by_name[name] for name in names}


def prepare(client):
    if not (SOURCE / 'server/app.py').is_file() or not (WEB / 'js/scene.js').is_file():
        sys.exit('Missing dependencies. Run git submodule update --init --recursive')
    by_name = client_packs(client)
    names = list(by_name)
    packs = list(by_name.values())
    fingerprint = [(p.name, p.stat().st_size, p.stat().st_mtime_ns) for p in sorted(packs)]
    build = hashlib.sha256(json.dumps(fingerprint).encode()).hexdigest()[:12]
    home = LOCAL / ('ao-' + build)
    home.mkdir(parents=True, exist_ok=True)
    os.environ.update(AO_CLIENTE=str(client), AO_RECURSOS='0', AO_VERSION_PAK='', AO_FUENTE='ao',
                      AO_CACHE_WEB=str(home / 'cache'))
    sys.path[:0] = [str(ROOT / 'deps/remao' / part) for part in ('server', 'tools')]
    import extract_paks as pk
    # The pinned REMAO reader predates update27. Mount every installed layer in numeric order.
    pk.ORDEN = [by_name[n].stem for n in names]
    pk.ruta_pak = lambda folder, name: by_name.get(name.lower())
    if not (home / 'ready').exists():
        print('Preparing private AO settings and server data…', flush=True)
        for part in ['server','proto']:
            shutil.copytree(SOURCE / part, home / part, dirs_exist_ok=True,
                            ignore=shutil.ignore_patterns('*.db', '*.bak.*', '__pycache__'))
        (home / 'data').mkdir(exist_ok=True)
        (home / 'corpus').mkdir(exist_ok=True)
        for name in ('content.db','all.db'):
            shutil.copyfile(SOURCE / 'corpus' / name, home / 'corpus' / name)
        # Mirror paks_cliente's last-layer settings layout, with bounded memory.
        out = home / 'extracted_paks/update26'
        latest = {}
        for n in names:
            for path, method, size, raw, offset in pk.entradas(by_name[n]):
                key = path.lower().lstrip('/')
                if not key.startswith('setting/') or key.endswith('/'):
                    continue
                if '..' in key.split('/') or ':' in key or '\\' in key:
                    raise ValueError('Invalid pack path')
                latest[key] = (by_name[n], method, size, raw, offset)
        for key, (path, method, size, raw, offset) in latest.items():
            with path.open('rb') as f:
                f.seek(offset)
                data = f.read(size)
            if method == 8:
                data = pk.descomprimir(data, raw)
            if data is None or len(data) != raw or method not in (0, 8):
                raise ValueError(f'Cannot read {key} in {path.name}')
            dest = out / key
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(data)
        if not (out / 'setting/eng/msg.xml').exists():
            sys.exit('This build requires the English AO1 client.')
        (home / 'ready').write_text(str(len(latest)))
    import assets
    assets._cacheado = ImageCache(assets.CACHE, assets.escribir_cache)
    assets.RAIZ = home
    assets.VERSION_FIJA.clear()
    sys.path[:0] = [str(home / 'server'), str(home / 'proto')]
    import transitable
    assets.indice()
    assets.sprites()
    assets.objetos_obd()
    # Warm shared sprite metadata once before parallel browser requests.
    print('Loading sprite definitions…', flush=True)
    assets.obd_sprites()
    assets.apariencia([26], 'b', 0, 0, 0)
    # Shared movement mask for the browser and Preservation. Overrides are in RAM only.
    for stage in STAGES:
        info = assets.info_mapa(stage)
        w, h = info['ancho'], info['alto']
        flags = assets.banderas_mapa(stage)
        if not w or not h or len(flags) != w*h:
            raise ValueError(f'Invalid grid for stage {stage}')
        # REMAO uses the v field to version the floor, collision and object URLs.
        floor = assets.suelo_mapa(stage)
        objects = assets.objetos_mapa(stage)['objetos']
        digest = hashlib.sha256(f'{stage}:{w}:{h}:'.encode())
        digest.update(flags)
        digest.update(floor)
        digest.update(json.dumps(objects, separators=(',', ':')).encode())
        MAP_META[stage] = dict(v=digest.hexdigest(), object_count=len(objects))
        bits = bytearray((w*h+7)//8)
        for i, flag in enumerate(flags):
            if flag & 3 == 0:
                j = (h-1-i//w)*w + i%w
                bits[j//8] |= 1 << (j%8)
        transitable._cargar()[stage] = (w,h,bytes(bits))
    print(f'{len(packs)} packs mounted. Settings: {(home / "ready").read_text()}.', flush=True)
    return home
