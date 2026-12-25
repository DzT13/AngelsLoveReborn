"""Synthetic pack and layout checks. No private client or database required."""
from pathlib import Path
import struct
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock

from setup_local import client_packs
from ui_resources import Catalog, parse_layout, state_path, uses_normal


class InterfaceResources(unittest.TestCase):
    def test_pack_precedence(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            for name in ('UPDATE26', 'update10', 'data1', 'update', 'update2', 'unrelated'):
                (root / (name + '.pak')).touch()
            packs = client_packs(root)
            self.assertEqual(list(packs), ['data1', 'update', 'update2', 'update10', 'update26'])
            self.assertEqual(packs['update26'].name, 'UPDATE26.pak')

    def test_alias_and_timed_first_frame(self):
        icon = dict(dir=r'Widgets\Small', normal='A,10,B,10', focus='C,10,D,10', disable='normal')
        self.assertEqual(state_path(icon, 'focus'), 'shape/widgets/small/c.shp')
        for state in ('down', 'disable'):
            self.assertTrue(uses_normal(icon, state))
            self.assertEqual(state_path(icon, state), 'shape/widgets/small/a.shp')

    def test_signed_header_anchor_and_invalid_shape(self):
        catalog = Catalog.__new__(Catalog)
        catalog.art = ['one', 'two']
        data = b'TLHS' + bytes(16) + struct.pack('<IIii', 60, 40, -5, 13)
        catalog.files = {'one': Mock(), 'two': Mock()}
        catalog.files['one'].read.return_value = data
        catalog.files['two'].read.return_value = data[:24]
        self.assertEqual(catalog.metrics(0), dict(width=60, height=40, anchor=[-5, 13]))
        with self.assertRaises(ValueError):
            catalog.metrics(1)

    def test_nested_geometry_visibility_and_cycles(self):
        xml = b"""<layouts>
          <template id="10" range="1,2,30,12"><style wsVisible="1"/></template>
          <window id="1" class="WND_CLASS_DLG_1" range="5,5,80,80" icon="0">
            <child>2</child><child>3</child>
          </window>
          <window id="2" range="8,9,30,12"><child>4</child></window>
          <window id="3" style="wsHidden"/>
          <window id="4" class="WND_CLASS_BUTTON" derive="10" icon="5"><child>1</child></window>
        </layouts>"""
        catalog = Catalog.__new__(Catalog)
        catalog.windows, catalog.templates, catalog.icons, catalog.colors = {}, {}, {}, {}
        catalog.text = {'4': {'title': 'Localized'}}
        catalog.source = lambda key: {'path': key}
        for tag, row in parse_layout(xml, 'test.xml'):
            table = catalog.windows if tag == 'window' else catalog.templates
            table[row['id']] = row
        result = catalog.layout('1')
        self.assertEqual([n['id'] for n in result['nodes']], ['1', '2', '4'])
        button = result['nodes'][-1]
        self.assertEqual(button['rect'], [13, 31, 30, 12])
        self.assertEqual(button['title'], 'Localized')
        self.assertEqual(result['gaps'], ['icon 5', '1'])
