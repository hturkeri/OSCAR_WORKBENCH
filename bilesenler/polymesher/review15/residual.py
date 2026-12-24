"""Export rejected cells and face tets as compact ASCII VTK, coordinates in metres."""
from pathlib import Path
import sys,os,json
sys.path.insert(0,str(Path(__file__).resolve().parent))
from repair import pm_gate,foam_binary,np
from probe import depth,dist

def export(case,report,out):
    if pm_gate.digest(case/'constant/polyMesh')!=report['sha256']:
        raise ValueError("Report does not match mesh")
    out.mkdir(parents=True,exist_ok=True)
    m=foam_binary.read_binary_polymesh(str(case))
    o,n,a,v,p=[m[k] for k in ('owner','neighbour','offsets','conn','points')]
    d=depth(m);l=len(n)
    patch=np.full(len(o),-1,np.int32)
    for j,b in enumerate(m['patches']):
        start=b['startFace'];patch[start:start+b['nFaces']]=j
    def labels(key):
        if key not in report['sets']:return np.empty(0,np.int32)
        return np.asarray(pm_gate.read_set(Path(report['path']).parent/report['sets'][key]['file'])[1],np.int32)
    cells=labels('concaveCells')
    faces=labels('lowQualityTetFaces')
    marked=np.zeros(len(d),bool);marked[cells]=True
    surface=marked[o]
    surface[:l]^=marked[n]
    def save(name,idx,cell):
        if not len(idx):return
        loops=[]
        for i,c in zip(idx,cell):
            loop=v[a[i]:a[i+1]]
            loops.append(loop if c==o[i] else loop[::-1])
        pts,ix=np.unique(np.concatenate(loops),return_inverse=True)
        nb=np.array([n[i] if i<l else -1 for i in idx])
        with (out/(name+'.vtk')).open('w',encoding='ascii') as f:
            f.write('# vtk DataFile Version 3.0\nPolyMesher 7 diagnostic, m\nASCII\nDATASET POLYDATA\n')
            f.write(f'POINTS {len(pts)} double\n')
            np.savetxt(f,p[pts],fmt='%.15g')
            f.write(f'POLYGONS {len(idx)} {len(ix)+len(idx)}\n')
            off=0
            for ring in loops:
                count=len(ring)
                f.write(str(count)+' '+' '.join(map(str,ix[off:off+count]))+'\n')
                off+=count
            f.write(f'CELL_DATA {len(idx)}\n')
            for key,arr in [('wallRow',d[cell]),('cellID',cell),('faceID',idx),('owner',o[idx]),('neighbour',nb),('patchID',patch[idx])]:
                f.write(f'SCALARS {key} int 1\nLOOKUP_TABLE default\n')
                np.savetxt(f,arr,fmt='%d')
    idx=np.flatnonzero(surface)
    c=o[idx].copy()
    c[~marked[c]]=n[idx[~marked[c]]]
    save('concaveCells',idx,c)
    save('lowQualityTetFaces',faces,o[faces])
    desc=dict(sha256=report['sha256'],patches=[b['name'] for b in m['patches']],
              concaveByRow=dist(d[cells]),tetFacesByPatch=dist(patch[faces]),
              internalTetPairs=dist(10*d[o[faces[faces<l]]]+d[n[faces[faces<l]]]))
    (out/'index.json').write_text(json.dumps(desc,indent=2))
    print(desc)
if __name__=='__main__':
    for name in sys.argv[1:]:
        case=Path(name)
        r=json.loads((case/'repair.json').read_text())['report']
        export(case,r,Path('diagnostics')/case.name)

