import json
from pathlib import Path
import sys
import tempfile
import unittest

import h5py
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from foamstudio.core.fluenth5 import MeshError, convert


def fixture(path):
    """Two tetrahedra sharing a face; Fluent normals point into C0.

    Face IDs deliberately put boundaries before interior. A boundary has only C1.
    Units mm and node/cell/face offsets exercise all three numbering translations.
    """
    points = np.array([[0,0,0], [1,0,0], [0,1,0], [0,0,1], [0,0,-1], [9,9,9]], float)
    faces = [[0,1,3], [1,2,3], [2,0,3], [1,0,4], [2,1,4], [0,2,4], [0,1,2]]
    c0 = [21,21,21,22,22,0,21]
    c1 = [0,0,0,0,0,22,22]
    centroids = [points[[0,1,2,3]].mean(axis=0), points[[0,1,2,4]].mean(axis=0)]
    for i, face in enumerate(faces):
        p = points[face]
        cell = c0[i] or c1[i]
        inward = np.dot(np.cross(p[1]-p[0], p[2]-p[0]), centroids[cell-21]-p.mean(axis=0)) > 0
        if inward != bool(c0[i]):
            faces[i] = face[::-1]
    with h5py.File(path, 'w') as f:
        m = f.create_group('meshes/1')
        m.attrs.update(dimension=[3], nodeCount=[6], faceCount=[7], cellCount=[2],
                       nodeOffset=[10], faceOffset=[30], cellOffset=[20], units=np.bytes_('mm'))
        for label, a, b in [('2',0,3), ('1',3,6)]:
            d = m.create_dataset('nodes/coords/'+label, data=points[a:b])
            d.attrs.update(minId=[11+a], maxId=[10+b])
        for label, a, b in [('2',0,3), ('1',3,7)]:
            g = m.create_group('faces/nodes/'+label)
            g.attrs.update(minId=[31+a], maxId=[30+b])
            g['nnodes'] = [3]*(b-a)
            g['nodes'] = np.array(faces[a:b]).ravel()+11
            for name, values in [('c0',c0), ('c1',c1)]:
                d = m.create_dataset(f'faces/{name}/{label}', data=values[a:b])
                d.attrs.update(minId=[31+a], maxId=[30+b])
        g = m.create_group('faces/zoneTopology')
        for key, data in dict(id=[1,2,3], minId=[31,34,37], maxId=[33,36,37],
                              zoneType=[3,3,2], shadowZoneId=[0,0,0]).items():
            g[key] = data
        g['name'] = [np.bytes_('wall:a;wall/a;interior')]
        g = m.create_group('cells/zoneTopology')
        for key, data in dict(id=[4], minId=[21], maxId=[22], cellType=[0]).items():
            g[key] = data
        g['name'] = [np.bytes_('fluid')]


class ConversionTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.source = self.root/'test.msh.h5'
        fixture(self.source)

    def run_conversion(self, **kwargs):
        return convert(self.source, self.root/'case', **kwargs)

    def test_two_tets_units_offsets_orientation_and_zones(self):
        r = self.run_conversion()
        self.assertEqual((r['cells'],r['faces'],r['points'],r['internal_faces']), (2,7,5,1))
        self.assertAlmostEqual(r['total_volume_m3'], 1e-9/3, places=20)
        self.assertLess(r['max_relative_closure_error'], 1e-14)
        self.assertEqual([p['name'] for p in r['patches']], ['wall_a','wall_a_2'])
        self.assertEqual([p['startFace'] for p in r['patches']], [1,4])
        self.assertEqual(r['discarded_unused_points'],1)
        for name in ['points','faces','owner','neighbour','boundary','cellZones','faceZones','conversion.json']:
            self.assertTrue((self.root/'case/constant/polyMesh'/name).is_file())

    def test_explicit_scale(self):
        r = self.run_conversion(scale=1)
        self.assertAlmostEqual(r['total_volume_m3'], 1/3)

    def test_never_overwrite(self):
        self.run_conversion()
        with self.assertRaisesRegex(MeshError, 'existing mesh'):
            self.run_conversion()

    def test_surface_rejected_without_output(self):
        with h5py.File(self.source, 'r+') as f:
            f['meshes/1'].attrs['cellCount'] = [0]
        with self.assertRaisesRegex(MeshError, 'Surface-only'):
            self.run_conversion()
        self.assertFalse((self.root/'case').exists())

    def test_periodic_rejected(self):
        with h5py.File(self.source, 'r+') as f:
            f['meshes/1/faces/zoneTopology/zoneType'][0] = 12
        with self.assertRaisesRegex(MeshError, 'coupling'):
            self.run_conversion()

    def test_bad_node_rejected(self):
        with h5py.File(self.source, 'r+') as f:
            f['meshes/1/faces/nodes/2/nodes'][0] = 100
        with self.assertRaisesRegex(MeshError, 'undefined node'):
            self.run_conversion()

    def test_interface_rejected(self):
        with h5py.File(self.source, 'r+') as f:
            f['meshes/1/faces/zoneTopology/zoneType'][0] = 24
        with self.assertRaisesRegex(MeshError, 'coupling'):
            self.run_conversion()

    def test_bad_section_rejected(self):
        with h5py.File(self.source, 'r+') as f:
            f['meshes/1/faces/nodes/1'].attrs['minId'] = [33]
        with self.assertRaisesRegex(MeshError, 'Gap/overlap'):
            self.run_conversion()

    def test_bad_orientation_rejected(self):
        with h5py.File(self.source, 'r+') as f:
            d = f['meshes/1/faces/nodes/2/nodes']
            d[:3] = d[:3][::-1]
        with self.assertRaises(MeshError):
            self.run_conversion()

    def test_2d_rejected(self):
        with h5py.File(self.source, 'r+') as f:
            f['meshes/1'].attrs['dimension'] = [2]
        with self.assertRaisesRegex(MeshError, '3-D'):
            self.run_conversion()

    def test_invalid_scale(self):
        for scale in [0,-1,float('nan'),float('inf')]:
            with self.assertRaisesRegex(MeshError, 'Scale'):
                self.run_conversion(scale=scale)

    def test_missing_cell_adjacency_rejected(self):
        with h5py.File(self.source, 'r+') as f:
            f['meshes/1/faces/c0/1'][0] = 200
        with self.assertRaisesRegex(MeshError, 'undefined cell'):
            self.run_conversion()


if __name__ == '__main__':
    unittest.main()
