"""Solver PDF limits and the separate partial-grid analysis path."""
import json
from pathlib import Path
import tempfile
import unittest

import numpy as np

from openfoam.tools.prepare_table import prepare
from pdf_table import generate
from test_openfoam_case import fixture


class PdfContractTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.source = self.root / 'pdf'
        self.dest = self.root / 'constant'

    def test_partial_grid_is_valid_for_analysis_only(self):
        manifold = self.root / 'manifold'
        manifold.mkdir()
        meta = {'schema': 'fgm-manifold-4', 'config': {'mechanism': 'gri30.yaml'}}
        (manifold / 'metadata.json').write_text(json.dumps(meta))
        columns = ['rho_kg_m3', 'omega_c_kg_m3_s', 'omega_C_kg_m3_s']
        np.savez(manifold / 'manifold.npz', Z=[0, 1], c=[0, 1], eta=[-1, 0, 1],
                 values=np.ones((2, 2, 3, len(columns))), columns=columns)
        for g in ([0], [0, .5], [.25, .75]):
            with self.subTest(g=g):
                generate(manifold, self.source, 3, g, overwrite=True, log=lambda _: None)
                with np.load(self.source / 'table.npz') as data:
                    np.testing.assert_array_equal(data['Zseg'], g)
                with self.assertRaisesRegex(ValueError, 'Zseg'):
                    prepare(self.source, self.dest)
                self.assertFalse(self.dest.exists())

    def test_invalid_import_preserves_prepared_case(self):
        fixture(self.source)
        prepare(self.source, self.dest)
        original = {p.name: p.read_bytes() for p in self.dest.iterdir()}
        path = self.source / 'table.npz'
        with np.load(path) as data:
            table = dict(data)
        for g in ([0], [0, .5], [.25, 1], [0, 0, 1], [0, .7, .6, 1],
                  [0, np.nan, 1], [0, np.inf, 1], [[0, 1]], [0, .25, 1]):
            with self.subTest(g=g):
                # Last case has a valid axis but the array contains only two g planes.
                np.savez(path, **{**table, 'Zseg': g})
                with self.assertRaisesRegex(ValueError, 'Zseg'):
                    prepare(self.source, self.dest)
                self.assertEqual({p.name: p.read_bytes() for p in self.dest.iterdir()}, original)

    def test_close_variance_nodes_remain_distinct_in_ascii(self):
        fixture(self.source)
        path = self.source / 'table.npz'
        with np.load(path) as data:
            table = dict(data)
        g = [0, .1, np.nextafter(.1, 1.), 1]
        table.update(Zseg=g, values=np.repeat(table['values'], 2, axis=1))
        np.savez(path, **table)
        prepare(self.source, self.dest)
        text = (self.dest / 'fgmTable').read_text()
        nodes = text.split('\nZseg\n4\n(\n')[1].split(');')[0]
        np.testing.assert_array_equal(np.fromstring(nodes, sep=' '), g)


if __name__ == '__main__':
    unittest.main()
