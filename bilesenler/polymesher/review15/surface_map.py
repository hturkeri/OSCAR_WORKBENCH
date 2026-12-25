"""Locate rejected wall-adjacent cell centroids on the pre-layer CAD triangles."""
from pathlib import Path
import sys,json
sys.path.insert(0,str(Path(__file__).resolve().parent))
from repair import *
import vtk
from vtk.util.numpy_support import vtk_to_numpy
from probe import depth
from collections import Counter
def run(case,surf,out,scale):
    r=json.loads((case/'repair.json').read_text())['report']
    assert pm_gate.digest(case/'constant/polyMesh')==r['sha256']
    a=vtk.vtkPolyDataReader();a.SetFileName(str(surf));a.ReadAllScalarsOn();a.Update()
    data=a.GetOutput()
    tree=vtk.vtkStaticCellLocator();tree.SetDataSet(data);tree.BuildLocator()
    faces=vtk_to_numpy(data.GetCellData().GetArray('face'))
    xyz=vtk_to_numpy(data.GetPoints().GetData())
    t=vtk_to_numpy(data.GetPolys().GetConnectivityArray()).reshape(-1,3)
    tri=xyz[t]
    edges=np.roll(tri,-1,axis=1)-tri
    normal=np.cross(edges[:,0],edges[:,1])
    area=np.linalg.norm(normal,axis=1)
    q=2*np.sqrt(3)*area/np.sum(edges**2,axis=(1,2))
    N=normal/area[:,None]
    nodefaces=[set() for _ in xyz]
    for i,v in enumerate(t):
        for k in v:nodefaces[k].add(i)
    m=foam_binary.read_binary_polymesh(str(case));d=depth(m)
    o,n,v,off=[m[k] for k in ['owner','neighbour','conn','offsets']]
    def ids(key):
        return pm_gate.read_set(Path(r['path']).parent/r['sets'][key]['file'])[1] if key in r['sets'] else []
    records=[]
    def locate(points,kind,idx,row):
        x=m['points'][points].mean(0)/scale
        a=[0.]*3;u=vtk.reference(0);b=vtk.reference(0);dist=vtk.reference(0.)
        tree.FindClosestPoint(x,a,u,b,dist)
        i=int(u); fan=np.array(sorted(set.union(*(nodefaces[p] for p in t[i]))))
        same=fan[faces[fan]==faces[i]]
        bend=np.degrees(np.arccos(np.clip(np.min(N[same]@N[i]),-1.,1.)))
        records.append((kind,idx,row,*a,np.sqrt(float(dist)),i,faces[i],round(float(q[i]),4),
                        round(float(q[fan].min()),4),len(np.unique(faces[fan])),round(float(bend),2)))
    for i in ids('concaveCells'):
        a=np.r_[np.flatnonzero(o==i),np.flatnonzero(n==i)]
        locate(np.unique(np.concatenate([v[off[j]:off[j+1]] for j in a])), 'cell',i,d[i])
    for i in ids('lowQualityTetFaces'):
        locate(v[off[i]:off[i+1]],'face',i,d[o[i]])
    import csv
    with open(out,'w',newline='') as f:
        w=csv.writer(f);w.writerow('kind id wallRow x y z distance triangle CADface quality localMinQuality nCADfaces normalSpreadDeg'.split());w.writerows(records)
    print(case,Counter(rec[-2] for rec in records),Counter(rec[8] for rec in records).most_common(8))
    if records:print(np.round(np.percentile(np.array([rec[-4:] for rec in records]),[0,25,50,75,100],axis=0),4))
if __name__=='__main__':run(Path(sys.argv[1]),Path(sys.argv[2]),sys.argv[3],float(sys.argv[4]))
