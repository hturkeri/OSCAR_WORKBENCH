"""Three-dimensional Cartesian cut-out mesh; stair-step surface approximation.

Dimensions follow Fig.3 (metres), nozzle plane z=0, floor z=-0.114.
The side duct/elbow is a union of perpendicular circular cylinders. Its
undimensioned outlet elevation is assumed equal to the chamber top.
No claim of body-fitted geometry or mesh independence is made.
"""
from pathlib import Path
import json
import numpy as np

def segment(a,b,h):return np.linspace(a,b,int(np.ceil((b-a)/h))+1)
def axis(parts):return np.unique(np.concatenate([segment(*p) for p in parts]))
def header(kind,name):return f'FoamFile {{ version 2.0; format ascii; class {kind}; object {name}; }}\n'

def generate(case,level='coarse'):
    factor={'coarse':1.,'medium':.67,'fine':.45}[level]
    x=axis([(-.4064,-.06,.045*factor),(-.06,.06,.006*factor),(.06,1.0414,.045*factor)])
    y=axis([(-.4064,-.06,.045*factor),(-.06,.06,.006*factor),(.06,.4064,.045*factor)])
    z=axis([(-.114,0,.025*factor),(0,.08,.005*factor),(.08,.2,.02*factor),(.2,1.1306,.05*factor)])
    X,Y,Z=np.meshgrid(*[(a[:-1]+a[1:])/2 for a in (x,y,z)],indexing='ij')
    chamber=(X*X+Y*Y<.4064**2)&~((X*X+Y*Y<.0508**2)&(Z<0))
    duct=(X>=.35)&(Y*Y+(Z-.8766)**2<.2032**2)
    riser=((X-.8382)**2+Y*Y<.2032**2)&(Z>=.8766)
    mask=chamber|duct|riser
    cells=np.argwhere(mask);ids=np.full(mask.shape,-1,dtype=int);ids[mask]=np.arange(len(cells))
    points=[];point_ids={};internal=[];bound={k:[] for k in ('airInlet','outlet','walls')}
    corners=[[(0,0,0),(0,0,1),(0,1,1),(0,1,0)],[(1,0,0),(1,1,0),(1,1,1),(1,0,1)],
             [(0,0,0),(1,0,0),(1,0,1),(0,0,1)],[(0,1,0),(0,1,1),(1,1,1),(1,1,0)],
             [(0,0,0),(0,1,0),(1,1,0),(1,0,0)],[(0,0,1),(1,0,1),(1,1,1),(0,1,1)]]
    offsets=[(-1,0,0),(1,0,0),(0,-1,0),(0,1,0),(0,0,-1),(0,0,1)]
    def vertex(key):
        if key not in point_ids:
            point_ids[key]=len(points);points.append((x[key[0]],y[key[1]],z[key[2]]))
        return point_ids[key]
    for owner,(i,j,k) in enumerate(cells):
        for direction,offset in enumerate(offsets):
            other=(i+offset[0],j+offset[1],k+offset[2])
            inside=all(0<=a<n for a,n in zip(other,mask.shape)) and mask[other]
            nei=int(ids[other]) if inside else -1
            if inside and nei<owner:continue
            face=[vertex((i+a,j+b,k+c)) for a,b,c in corners[direction]]
            if inside:internal.append((face,owner,nei));continue
            fc=np.mean([points[v] for v in face],axis=0)
            patch='walls'
            if direction==4 and abs(fc[2])<1e-12 and .01745<np.hypot(*fc[:2])<.0508:patch='airInlet'
            if direction==5 and abs(fc[2]-z[-1])<1e-12 and (fc[0]-.8382)**2+fc[1]**2<.2032**2:patch='outlet'
            bound[patch].append((face,owner,-1))
    # OpenFOAM requires internal faces ordered by owner then neighbour.
    internal.sort(key=lambda f:(f[1],f[2]));faces=internal+sum(bound.values(),[])
    directory=Path(case)/'constant/polyMesh';directory.mkdir(parents=True,exist_ok=True)
    def write(name,kind,items):
        (directory/name).write_text(header(kind,name)+str(len(items))+'\n(\n'+'\n'.join(items)+'\n)\n')
    write('points','vectorField',['('+ ' '.join(f'{a:.12g}' for a in p)+')' for p in points])
    write('faces','faceList',['4('+ ' '.join(map(str,f[0]))+')' for f in faces])
    write('owner','labelList',[str(f[1]) for f in faces])
    write('neighbour','labelList',[str(f[2]) for f in internal])
    start=len(internal);patches=[];geometry={}
    for name,items in bound.items():
        assert items,name
        patches.append(f'{name} {{ type {"wall" if name=="walls" else "patch"}; nFaces {len(items)}; startFace {start}; }}')
        start+=len(items)
        fc=np.array([np.mean([points[v] for v in f[0]],axis=0) for f in items])
        areas=np.array([np.linalg.norm(np.cross(np.array(points[f[0][1]])-points[f[0][0]],np.array(points[f[0][3]])-points[f[0][0]])) for f in items])
        geometry[name]=(fc,areas)
    write('boundary','polyBoundaryMesh',patches)
    centers=np.column_stack((X[mask],Y[mask],Z[mask]));volumes=np.diff(x)[:,None,None]*np.diff(y)[None,:,None]*np.diff(z)[None,None,:]
    np.savez(Path(case)/'mesh_geometry.npz',centers=centers,volumes=volumes[mask],**{n+'_centers':v[0] for n,v in geometry.items()},**{n+'_areas':v[1] for n,v in geometry.items()})
    report={'level':level,'cells':len(cells),'faces':len(faces),'points':len(points),'volume_m3':float(volumes[mask].sum()),'boundary_faces':{k:len(v) for k,v in bound.items()},'geometry':'3D stair-step, side exit; not body fitted'}
    (Path(case)/'mesh_report.json').write_text(json.dumps(report,indent=2));print(report)
    return centers,geometry
