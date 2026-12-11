"""Conformal periodic sector/box fixtures with shuffled shadow faces and anchors."""
from pathlib import Path
import tempfile, unittest
import h5py
import numpy as np
try:
    from foamstudio.core.fluenth5 import convert, MeshError, read_mesh, prepare
except ImportError:
    from fluent_h5_to_foam import convert, MeshError, read_mesh, prepare


def periodic_fixture(path, rotational=True, one_sided=False):
    n=3
    idx=lambda i,j,k: (i*(n+1)+j)*(n+1)+k
    # Tilt the axis and move it off the origin to catch axis/centre mistakes.
    axis=np.array([1.,2.,3.]); axis/=np.linalg.norm(axis)
    u=np.cross(axis,[0,0,1.]); u/=np.linalg.norm(u); v=np.cross(axis,u)
    origin=np.array([2.,-3.,1.])
    pts=[]
    for i in range(n+1):
        for j in range(n+1):
            for k in range(n+1):
                if rotational:
                    th=j/n*np.pi/3; r=1+i/n
                    pts.append(origin+r*(np.cos(th)*u+np.sin(th)*v)+k/n*axis)
                else: pts.append([i/n,j/n*2,k/n])
    pts=np.array(pts); faces={}; cells=0
    for i in range(n):
        for j in range(n):
            for k in range(n):
                cells+=1
                q=[idx(i,j,k),idx(i+1,j,k),idx(i+1,j+1,k),idx(i,j+1,k),idx(i,j,k+1),idx(i+1,j,k+1),idx(i+1,j+1,k+1),idx(i,j+1,k+1)]
                centre=pts[q].mean(0)
                for local in ([0,1,2,3],[4,5,6,7],[0,1,5,4],[3,2,6,7],[0,3,7,4],[1,2,6,5]):
                    face=[q[t] for t in local]; key=tuple(sorted(face))
                    if key in faces: faces[key]['c1']=cells; continue
                    p=pts[face]
                    if np.dot(np.cross(p[1]-p[0],p[2]-p[0]),centre-p.mean(0))<0: face.reverse()
                    js=[(t//(n+1))%(n+1) for t in face]
                    side='a' if all(t==0 for t in js) else 'b' if all(t==n for t in js) else 'wall'
                    faces[key]=dict(nodes=face,c0=cells,c1=0,side=side)
    groups={s:[] for s in ['internal','a','wall','b']}
    for f in faces.values(): groups['internal' if f['c1'] else f['side']].append(f)
    groups['b']=groups['b'][::-1]
    ordered=sum(groups.values(),[])
    # Deliberately choose different cyclic anchors.
    for i,f in enumerate(ordered): f['nodes']=np.roll(f['nodes'],i%4).tolist()
    shadow=np.zeros(len(ordered),dtype=int)
    ai=[i for i,f in enumerate(ordered) if not f['c1'] and f['side']=='a']
    bi=[i for i,f in enumerate(ordered) if not f['c1'] and f['side']=='b']
    for a in ai:
        key=sorted(t+n*(n+1) for t in ordered[a]['nodes'])
        b=next(t for t in bi if sorted(ordered[t]['nodes'])==key)
        if not one_sided: shadow[a]=b+1
        shadow[b]=a+1
    with h5py.File(path,'w') as f:
        m=f.create_group('meshes/1');m.attrs.update(dimension=[3],nodeCount=[len(pts)],faceCount=[len(ordered)],cellCount=[cells],units=np.bytes_('m'))
        d=m.create_dataset('nodes/coords/1',data=pts);d.attrs.update(minId=[1],maxId=[len(pts)])
        g=m.create_group('faces/nodes/1');g.attrs.update(minId=[1],maxId=[len(ordered)])
        g['nnodes']=[4]*len(ordered);g['nodes']=np.array([x['nodes'] for x in ordered]).ravel()+1
        for key in ['c0','c1','shadow']:
            data=shadow if key=='shadow' else [x[key] for x in ordered]
            d=m.create_dataset('faces/'+key+'/1',data=data);d.attrs.update(minId=[1],maxId=[len(ordered)])
        ends=np.cumsum([len(x) for x in groups.values()]);starts=np.r_[1,ends[:-1]+1]
        g=m.create_group('faces/zoneTopology')
        for key,data in dict(id=[1,2,3,4],minId=starts,maxId=ends,zoneType=[2,12,3,8],shadowZoneId=[0,4,0,2]).items():g[key]=data
        g['name']=[np.bytes_('interior;periodic_a;walls;periodic_b')]
        g=m.create_group('cells/zoneTopology')
        for key,data in dict(id=[5],minId=[1],maxId=[cells],cellType=[4]).items():g[key]=data
        g['name']=[np.bytes_('fluid')]
    return axis,origin

class PeriodicTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name);self.source=self.root/'periodic.msh.h5'
    def test_rotation_pairs_face_order_and_vertex_anchors(self):
        axis,origin=periodic_fixture(self.source)
        mesh=read_mesh(self.source);p,c,o,n,owner,neighbour,patches,*_=prepare(mesh)
        a,b=[x for x in patches if x['type']=='cyclic']
        self.assertEqual(a['transform'],'rotational')
        self.assertAlmostEqual(a['rotationAngleDegrees'],60)
        self.assertAlmostEqual(abs(np.dot(a['rotationAxis'],axis)),1)
        self.assertLess(np.linalg.norm(np.cross(np.array(a['rotationCentre'])-origin,axis)),1e-12)
        angle=np.pi/3;K=np.array([[0,-axis[2],axis[1]],[axis[2],0,-axis[0]],[-axis[1],axis[0],0]])
        R=np.eye(3)+np.sin(angle)*K+(1-np.cos(angle))*K@K
        for k in range(a['nFaces']):
            i=a['startFace']+k;j=b['startFace']+k
            x=p[n[o[i]:o[i+1]]];y=p[n[o[j]:o[j+1]]]
            np.testing.assert_allclose((x-origin)@R.T+origin,y[[0,3,2,1]],atol=1e-12)
        r=convert(self.source,self.root/'case');self.assertGreater(r['min_cell_volume_m3'],0)
    def test_translation_one_sided_mapping(self):
        periodic_fixture(self.source,False,True)
        r=convert(self.source,self.root/'case');a,b=[p for p in r['patches'] if p['type']=='cyclic']
        np.testing.assert_allclose(a['separationVector'],[0,2,0])
        np.testing.assert_allclose(b['separationVector'],[0,-2,0])
        self.assertEqual(a['neighbourPatch'],b['name'])
    def test_corrupt_shadow_keeps_case_untouched(self):
        periodic_fixture(self.source)
        with h5py.File(self.source,'r+') as f:
            d=f['meshes/1/faces/shadow/1'];a=np.flatnonzero(d[:]);d[a[0]]=1
        with self.assertRaisesRegex(MeshError,'shadow'):convert(self.source,self.root/'case')
        self.assertFalse((self.root/'case').exists())
    def test_nonrigid_periodic_rejected(self):
        periodic_fixture(self.source)
        with h5py.File(self.source,'r+') as f:
            d=f['meshes/1/nodes/coords/1'];d[12]=d[12]+[.1,0,0]
        with self.assertRaisesRegex(MeshError,'rigid match'):convert(self.source,self.root/'case')
    def test_rotation_metadata_preserves_axis_origin(self):
        axis,origin=periodic_fixture(self.source)
        entries=dict(zip(('ai','aj','ak','x-origin','y-origin','z-origin'),[*axis,*origin]))
        body=' '.join(f'({k} . {v})' for k,v in entries.items())
        with h5py.File(self.source,'r+') as f:
            f['settings/Thread Variables']=[np.bytes_(f'(39 (2 periodic periodic_a 1)((angular? . #t) {body}))')]
        r=convert(self.source,self.root/'case')
        a=next(p for p in r['patches'] if p['name']=='periodic_a')
        np.testing.assert_allclose(a['rotationCentre'],origin)
        np.testing.assert_allclose(a['rotationAxis'],axis)
    def test_pressure_jump_is_not_silently_lost(self):
        periodic_fixture(self.source,False)
        with h5py.File(self.source,'r+') as f:
            f['settings/Thread Variables']=[np.bytes_('(39 (2 periodic periodic_a 1)((angular? . #f) (p-jump . 100)))')]
        with self.assertRaisesRegex(MeshError,'pressure jump'):convert(self.source,self.root/'case')
    def test_incorrect_axis_metadata_rejected(self):
        periodic_fixture(self.source)
        with h5py.File(self.source,'r+') as f:
            f['settings/Thread Variables']=[np.bytes_('(39 (2 periodic periodic_a 1)((angular? . #t) (ai . 0) (aj . 0) (ak . 1)))')]
        with self.assertRaisesRegex(MeshError,'rigid match'):convert(self.source,self.root/'case')

if __name__=='__main__':unittest.main()
