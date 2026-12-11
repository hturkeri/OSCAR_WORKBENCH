import sys, unittest
from pathlib import Path
import numpy as np
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from foamstudio.core.model import Injection
from foamstudio.core.injection_display import injection_vectors

class InjectionDisplayTests(unittest.TestCase):
    def test_position_axis_and_half_angles(self):
        for direction in ([1,0,0], [0,0,-3], [1,2,3]):
            inj = Injection('test', position=[.1,.2,.3], direction=direction, inner_angle=10, outer_angle=30)
            position, axis, rings = injection_vectors(inj)
            np.testing.assert_allclose(position, inj.position)
            np.testing.assert_allclose(np.linalg.norm(axis), 1)
            for key, angle in [('inner',10),('outer',30)]:
                np.testing.assert_allclose(np.linalg.norm(rings[key],axis=1),1)
                np.testing.assert_allclose(rings[key] @ axis,np.cos(np.deg2rad(angle)))

    def test_zero_cone_and_invalid_geometry(self):
        self.assertEqual(injection_vectors(Injection('jet',outer_angle=0))[2],{})
        for kwargs in ({'direction':[0,0,0]}, {'position':[float('nan'),0,0]},
                       {'inner_angle':20,'outer_angle':10}):
            with self.assertRaises(ValueError):
                injection_vectors(Injection('bad',**kwargs))
