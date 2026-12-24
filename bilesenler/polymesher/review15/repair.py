import sys,ctypes,time,shutil,json
from pathlib import Path
D=Path(__file__).resolve().parent
sys.path[:0]=[str(D),str(D.parent/'pmgui')]
from join_faces import merge
from layers import chains,measure
import foam_binary,pm_gate
import numpy as np

def repair(src,out,steps=150,limit=.8,margin=.0002):
    src=Path(src).resolve()
    out=Path(out).resolve()
    if out.exists() or out.is_relative_to(src):raise ValueError("Choose a new independent output path")
    if not (0<=steps<=1000 and 0<limit<=1 and 0<margin<.01):raise ValueError("Invalid repair parameters")
    t=time.perf_counter()
    shutil.copytree(src/'constant/polyMesh',out/'constant/polyMesh',ignore=shutil.ignore_patterns("sets"))
    m=foam_binary.read_binary_polymesh(str(out))
    if not all(m[k].dtype==np.int32 for k in ('offsets','conn','owner','neighbour')):
        raise ValueError("Expected 32-bit addressing")
    if not np.isfinite(m['points']).all():raise ValueError("Invalid coordinates")
    end=len(m['neighbour'])
    for patch in m['patches']:
        if patch['startFace']!=end or patch['nFaces']<0:raise ValueError("Invalid patch ranges")
        end+=patch['nFaces']
    if end!=len(m['owner']):raise ValueError("Incomplete boundary")
    if not m['patches'] or any(x['type'] not in ('patch','wall') for x in m['patches']):
        raise ValueError('Local repair requires uncoupled wall/patch boundaries')
    if any((out/'constant/polyMesh'/z).exists() for z in ('cellZones','faceZones','pointZones')):
        raise ValueError('Local repair cannot remap zones')
    if m['conn'].min()<0 or m['conn'].max()>=len(m['points']) or np.diff(m['offsets']).min()<3:
        raise ValueError('Invalid face addressing')
    if (m['owner'].min()<0 or m['neighbour'].min(initial=0)<0 or
        max(m['owner'].max(),m['neighbour'].max(initial=-1))>=len(m['owner'])):
        raise ValueError('Invalid cell addressing')
    meta=src/'bl_kayit.json'
    from layer_header import read
    bl=read(meta)
    depth=int(bl.get("istek",{}).get("n",0))
    stack=chains(m,depth,bl.get("yamalar")) if 0<depth<=100 else np.empty((0,1),np.int32)
    stack=np.ascontiguousarray(stack,dtype=np.int32)
    if depth:
        selected=bl.get('yamalar')
        a0,v0=m['offsets'],m['conn']
        rings=[v0[a0[b['startFace']]:a0[b['startFace']+b['nFaces']]]
               for b in m['patches'] if (b['name'] in selected if selected else b['type']=='wall')]
        if not rings or not len(stack) or not np.array_equal(np.unique(np.concatenate(rings)),stack[:,0]):
            raise ValueError("Incomplete layer mapping; original mesh retained")
        del rings,a0,v0
    del bl
    merged=merge(m,out/'constant/polyMesh')
    if merged:m=foam_binary.read_binary_polymesh(str(out))
    from columns import consolidate
    joined=consolidate(m,out/'constant/polyMesh') if not (out/'constant/polyMesh/faceZones').exists() else 0
    if joined:m=foam_binary.read_binary_polymesh(str(out))
    print("joined",joined,flush=True)
    print("columns",len(stack),depth,flush=True)
    p=m['points'];o=m['owner'];n=m['neighbour'];v=m['conn'];a=m['offsets']
    file=out/'constant/polyMesh/points'
    with file.open('rb') as stream:head=stream.read(4096)
    offset=head.index(b'(',head.index(b'}'))+1
    if (b'LSB;label=32;scalar=64' not in head[:offset] or file.stat().st_size<offset+p.nbytes):raise ValueError("Expected binary little-endian doubles")
    with file.open('rb') as stream:
        stream.seek(offset)
        view=memoryview(p).cast('B')
        for start in range(0,p.nbytes,1048576):
            chunk=view[start:start+1048576]
            if stream.read(len(chunk))!=chunk.tobytes():raise ValueError('Unexpected points format')
        del view,chunk
    orig=p.copy()
    nc=max(int(o.max()),int(n.max(initial=-1)))+1
    if not (len(o)>=len(n) and v.min()>=0 and v.max()<len(p) and o.min()>=0 and n.min(initial=0)>=0 and nc<=len(o) and np.diff(a).min()>=3):raise ValueError("Invalid topology")
    args=[p,a,v,o,n]
    if not all(x.flags.c_contiguous and x.dtype==np.int32 for x in args[1:]):raise ValueError("Expected compact int32")
    dll=ctypes.CDLL(str(D/'convex.dll'))
    f=dll.project
    f.argtypes=[ctypes.c_int]*4+[ctypes.c_void_p]*5+[ctypes.c_int,ctypes.c_double,ctypes.c_double,ctypes.c_void_p,ctypes.c_int,ctypes.c_int,ctypes.c_void_p]
    result=f(len(p),len(o),len(n),nc,*(x.ctypes.data for x in args),steps,limit,margin,stack.ctypes.data,len(stack),depth,None)
    if result<0 or not np.isfinite(p).all():raise ValueError("Projection failed")
    b=v[a[len(n)]:]
    if not np.array_equal(p[b],orig[b]):raise RuntimeError("Boundary changed")
    # Only the isolated candidate is writable. Keep the header and footer.
    with file.open('r+b') as stream:
        stream.seek(offset)
        p.tofile(stream)
    passes=[]
    # Trying all prefixes of every column is quadratic in layer count.
    # Keep widespread deep-stack failures out of this local search; checkMesh
    # still assesses the full projected mesh, and no failed result is published.
    extensive=depth>8 and result>256
    if extensive:print('Deep-layer topology search skipped, residual cells',result,flush=True)
    if result and steps and not extensive:
        from finish import finish
        for _ in range(2):
            state=finish(file.parent,m,orig,stack,limit)
            passes.append(state)
            result=state['remaining']
            nc=state['cells']
            if not result or state['collapsed']:break
            m=foam_binary.read_binary_polymesh(str(out))
            p=m['points']
    junction={}
    if steps and (not passes or not passes[-1]['collapsed']) and result<=256:
        from junction import adjust
        junction,p=adjust(out,orig,stack,limit)
        result=junction['remaining']
    del args,m,b,o,n,v,a
    delta=np.linalg.norm(p-orig,axis=1)
    heights=measure(stack,orig,p)
    if heights:
        for j,(low,change) in enumerate(zip(heights['minProjection'],heights['maxLengthChange'])):
            tol=(.05 if j==0 else .12)+1.e-9
            if not (low>=1-tol and change<=tol):raise ValueError("Layer motion out of bounds")
    stats=dict(source=str(src),deepSearchSkipped=extensive,merged=merged,internalJoined=joined,topology=passes,junction=junction,layers=heights,cells=nc,moved=int((delta>0).sum()),maxMove=float(delta.max()),boundaryFixed=True,
               steps=steps,limit=limit,margin=margin,seconds=time.perf_counter()-t,concave=result)
    del p,orig,stack,delta
    print(stats,flush=True)
    r=pm_gate.check(out,out.parent/(out.name+'_checks'))
    stats['report']=r
    (out/'repair.json').write_text(json.dumps(stats,indent=2),encoding='utf8')
    print(pm_gate.summary(r),r['metrics'])
    return r

if __name__=='__main__':
    import argparse
    ap=argparse.ArgumentParser()
    ap.add_argument('src');ap.add_argument('out')
    ap.add_argument('--steps',type=int,default=150)
    ap.add_argument('--limit',type=float,default=.8)
    ap.add_argument('--margin',type=float,default=.0002)
    r=repair(**vars(ap.parse_args()))
    sys.exit(['PASS','FAIL','ERROR'].index(r['status']))
