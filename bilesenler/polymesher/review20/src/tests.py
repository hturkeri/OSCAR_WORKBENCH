import unittest
from replay20 import *
from foam_binary import read_binary_polymesh
class InterfaceTests(unittest.TestCase):
    def setUp(self):
        self.r=[[0,1,2],[2,3,0]]
        self.q=[[0,1,2,3]]
        self.x=dict(points=np.eye(4,3),offsets=np.array([0,3,6,9],np.int32),conn=np.array([0,1,2,2,3,0,0,3,1],np.int32),owner=np.array([0,0,0],np.int32),neighbour=np.array([1,1],np.int32),patches=[dict(name='wall',type='wall',nFaces=1,startFace=2)])
        self.args=(np.array([0]),np.array([2]),np.array([[6,4,0,1,2,3]]))
    def test_join(self):
        self.assertEqual(border(self.r),border(self.q))
        m,keep,_,_=apply(self.x,*self.args)
        self.assertEqual(m['conn'].tolist(),[0,1,2,3,0,3,1])
        self.assertEqual(m['patches'][0]['startFace'],1)
        self.assertEqual(keep.tolist(),list(range(4)))
    def test_flip(self):
        self.assertNotEqual(border(self.r),border([[0,3,2,1]]))
    def test_diagonal(self):
        self.assertEqual(border(self.r),border([[1,2,3],[3,0,1]]))
    def test_distinct_pair(self):
        self.x['neighbour'][1]=2
        with self.assertRaises(ValueError):apply(self.x,*self.args)
    def test_roundtrip(self):
        m=apply(self.x,*self.args)[0]
        raw=b'FoamFile {}\n1\n(\nwall { type wall; nFaces 1; startFace 2; }\n)\n'
        with tempfile.TemporaryDirectory() as d:
            d=Path(d)
            for name,parts in chunks(m,raw):
                with (d/name).open('xb')as f:f.writelines(parts)
            self.assertEqual(digest(d),signature(chunks(m,raw)))
            other=read_binary_polymesh(d)
            for key in ('points','conn','offsets','owner','neighbour'):np.testing.assert_array_equal(other[key],m[key])
    def test_foreign_input(self):
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaises(ValueError):build(Path(d))
if __name__=='__main__':unittest.main()
