"""Read-only catalogue for the English AO1 interface, independent of the game server."""
from collections import Counter
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
import re
import struct
import sys
import xml.etree.ElementTree as ET

from setup_local import ROOT, client_packs

STATES = ('normal', 'focus', 'down', 'disable')
LAYOUT = re.compile(r'setting/eng/wnd(text)?[0-9]+\.xml')
AUXILIARY = {'setting/globalwnd.xml', 'setting/wnddef.xml', 'setting/eng/wnddef.xml',
             'setting/eng/string.xml', 'setting/eng/msg.xml'}


@dataclass(frozen=True)
class Entry:
    pack: Path
    method: int
    size: int
    raw: int
    offset: int

    def read(self):
        import extract_paks
        if self.method not in (0, 8) or max(self.raw, self.size) > 32 * 1024 * 1024:
            raise ValueError('Unsupported UI resource')
        with self.pack.open('rb') as file:
            file.seek(self.offset)
            data = file.read(self.size)
        if self.method == 8:
            data = extract_paks.descomprimir(data, self.raw)
        if data is None or len(data) != self.raw:
            raise ValueError(f'Incomplete resource in {self.pack.name}')
        return data


def numbers(value, count):
    parts = (value or '').split(',')
    return [int(t) if re.fullmatch(r'-?\d+', t.strip()) else 0
            for t in (parts + ['0'] * count)[:count]]


def uses_normal(icon, state):
    return state != 'normal' and icon.get(state, '').strip().lower() in ('normal', '')


def state_path(icon, state):
    # States can alias normal or contain a timed sequence. Show the first frame.
    name = icon.get(state, 'normal').split(',')[0].strip()
    if uses_normal(icon, state):
        name = icon.get('normal', '').split(',')[0].strip()
    folder = icon.get('dir', '').replace('\\', '/').strip('/')
    return '/'.join(filter(None, ('shape', folder, name + '.shp'))).lower()


def parse_layout(payload, source):
    for node in ET.fromstring(payload):
        if node.tag not in ('window', 'template', 'color', 'icon') or 'id' not in node.attrib:
            continue
        row = dict(node.attrib, source=source)
        if node.tag in ('window', 'template'):
            row['children'] = [(t.text or '').strip() for t in node.findall('child')]
            styles = set(row.get('style', '').replace(',', ' ').split())
            for style in node.findall('style'):
                styles.update(style.attrib)
            row['styles'] = sorted(styles)
            row['events'] = [t.tag for t in node if t.tag.startswith('On')]
        yield node.tag, row


class Catalog:
    def __init__(self, client):
        tools = ROOT / 'deps' / 'remao' / 'tools'
        if not (tools / 'extract_paks.py').is_file():
            raise SystemExit('Run git submodule update --init --recursive first.')
        sys.path.insert(0, str(tools))
        import extract_paks
        packs = client_packs(client)
        self.packs = [p.name for p in packs.values()]
        self.files, self.history = {}, {}
        self.groups = Counter()
        for pack in packs.values():
            for name, *data in extract_paks.entradas(pack):
                key = name.replace('\\', '/').lstrip('/').lower()
                if key.endswith('/') or not (key.endswith('.shp') or key.startswith('font/')
                                              or LAYOUT.fullmatch(key) or key in AUXILIARY):
                    continue
                if key not in self.files and key.endswith('.shp'):
                    self.groups['/'.join(key.split('/')[:2])] += 1
                if key in self.files:
                    self.history.setdefault(key, [self.files[key].pack.name]).append(pack.name)
                self.files[key] = Entry(pack, *data)

        self.windows, self.templates, self.icons, self.colors, self.text = {}, {}, {}, {}, {}
        tables = dict(window=self.windows, template=self.templates, icon=self.icons, color=self.colors)
        self.sources = []
        for key in sorted(self.files):
            if match := LAYOUT.fullmatch(key):
                counts = Counter()
                for tag, row in parse_layout(self.files[key].read(), key):
                    table = self.text if match[1] else tables[tag]
                    table.setdefault(row['id'], row)
                    counts[tag] += 1
                self.sources.append(dict(self.source(key), counts=counts))
            elif key in AUXILIARY or key.startswith('font/'):
                self.sources.append(self.source(key))
        if not self.windows or not self.icons:
            raise ValueError('No English wndNN.xml layouts and icons in this install.')
        self.paths = {state_path(icon, state) for icon in self.icons.values() for state in STATES}
        self.art = sorted(self.paths & self.files.keys())
        self.index = {path: n for n, path in enumerate(self.art)}

    def source(self, key):
        entry = self.files[key]
        return dict(path=key, pack=entry.pack.name, layers=self.history.get(key, [entry.pack.name]),
                    bytes=entry.raw)

    def inventory(self):
        return dict(packs=self.packs, sources=self.sources,
                    counts=dict(windows=len(self.windows), templates=len(self.templates),
                                icons=len(self.icons), colors=len(self.colors), text=len(self.text),
                                labels=sum(bool(t.get('title') or t.get('tooltext')) for t in self.text.values()),
                                offsets=sum('pos' in i for i in self.icons.values()),
                                buttons=sum(w.get('class') == 'WND_CLASS_BUTTON' for w in self.windows.values()),
                                shapes=len(self.art), missing=len(self.paths) - len(self.art)),
                    states={s: Counter('alias' if uses_normal(i, s) else
                                       'sequence' if ',' in i.get(s, '') else 'single'
                                       for i in self.icons.values()) for s in STATES},
                    fonts=Counter(w['font'] for w in self.windows.values() if 'font' in w),
                    groups={k: self.groups['shape/' + k] for k in
                            ('log', 'wnd01', 'wndstar', 'font', 'cursor', 'skill', 'item')},
                    missing=sorted(self.paths - self.index.keys()))

    def labels(self, key):
        w = self.windows[key]
        text = self.text.get(key, {})
        return {name: text.get(name) or w.get(name, '') for name in ('title', 'tooltext')}

    def directory(self):
        return [dict(id=key, kind=row.get('class', '').removeprefix('WND_CLASS_'),
                     **self.labels(key)) for key, row in self.windows.items()]

    def resolve(self, key, trail=()):
        row = self.windows[key]
        base = row.get('derive')
        if base in self.templates:
            parent = self.templates[base]
        elif base in self.windows and base not in (*trail, key) and len(trail) < 12:
            parent = self.resolve(base, (*trail, key))
        else:
            return row
        # Never inherit a containing window's children, class or placeholder text.
        result = {k: v for k, v in parent.items() if k not in ('class', 'title', 'tooltext')}
        result.update(row)
        result['styles'] = row['styles'] or parent['styles']
        return result

    @lru_cache(maxsize=512)
    def metrics(self, index):
        raw = self.files[self.art[index]].read()
        if raw[:4] != b'TLHS' or len(raw) < 36:
            raise ValueError('Unsupported shape format')
        w, h, ax, ay = struct.unpack_from('<IIii', raw, 20)
        if not (0 < w <= 4096 and 0 < h <= 4096):
            raise ValueError('Invalid shape size')
        return dict(width=w, height=h, anchor=[ax, ay])

    def frame(self, path):
        index = self.index.get(path)
        if index is None:
            return dict(path=path, missing=True)
        try:
            return dict(self.source(path), index=index, **self.metrics(index))
        except ValueError:
            return dict(path=path, missing=True)

    @lru_cache(maxsize=32)
    def pixels(self, index):
        import sprites
        self.metrics(index)
        return bytes(sprites.tlhs(self.files[self.art[index]].read())['rgba'])

    def layout(self, key):
        nodes, icons, gaps = [], {}, []
        def visit(k, ox, oy, trail):
            if k in trail or k not in self.windows or len(trail) > 16 or len(nodes) >= 400:
                gaps.append(k)
                return
            row = self.resolve(k)
            styles = row['styles']
            if trail and styles and 'wsVisible' not in styles:
                return
            x, y, w, h = numbers(row.get('range'), 4)
            x, y = (ox + x, oy + y) if trail else (0, 0)
            kind = row.get('class', '').removeprefix('WND_CLASS_')
            # REMAO's estimated dialog client-area origin, distinct from SHP anchors.
            inset = kind in ('DLG_1', 'DLG_2', 'DIALOG')
            left, top = (x + 4, y + 20) if inset else (x, y)
            icon_id = row.get('icon')
            if icon_id == '0':
                icon_id = None
            if icon_id in self.icons and icon_id not in icons:
                icon = self.icons[icon_id]
                icons[icon_id] = dict(offset=numbers(icon.get('pos'), 2),
                                      states={s: self.frame(state_path(icon, s)) for s in STATES},
                                      aliases=[s for s in STATES if uses_normal(icon, s)])
            elif icon_id and icon_id not in self.icons:
                gaps.append('icon ' + icon_id)
            color = self.colors.get(row.get('fcolor'), {}).get('normal', '255,255,255')
            nodes.append(dict(id=k, kind=kind, rect=[x, y, w, h], origin=[left, top],
                              range=row.get('range'), icon=icon_id, font=row.get('font'),
                              color=numbers(color, 3), styles=styles, inset=inset,
                              source=self.source(row['source']), **self.labels(k)))
            for child in row['children']:
                visit(child, left, top, (*trail, k))
        visit(key, 0, 0, ())
        return dict(nodes=nodes, icons=icons, gaps=gaps)
