from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parent))
from repair import np,foam_binary,ctypes,D,time
from finish import compact

def adjust(dest,base,stack,limit=.8):
    m=foam_binary.read_binary_polymesh(str(dest))
    p,a,v,o,n=[m[k] for k in ('points','offsets','conn','owner','neighbour')]
    nc=int(max(o.max(),n.max(initial=-1)))+1
    if not (p.shape==base.shape and base.dtype==p.dtype==np.float64
            and all(x.flags.c_contiguous for x in (p,base,a,v,o,n,stack))
            and all(t.dtype==np.int32 for t in (a,v,o,n,stack))
            and stack.ndim==2 and (not stack.size or (stack.min()>=0 and stack.max()<len(p)))):
        raise ValueError("Invalid column data for junction repair")
    def boundary_nodes():
        return [np.unique(v[a[b['startFace']]:a[b['startFace']+b['nFaces']]]) for b in m['patches']]
    before=boundary_nodes()
    old=p.copy()
    lib=ctypes.CDLL(str(D/'junction.dll'))
    f=lib.junction
    I=ctypes.c_int;P=ctypes.c_void_p
    f.argtypes=[I]*4+[P]*5+[I,P,I,P,ctypes.c_double,P,P]
    patches=np.repeat(np.arange(len(m['patches']),dtype=np.int32),[b['nFaces'] for b in m['patches']])
    if len(patches)!=len(o)-len(n):raise ValueError("Invalid boundary ranges")
    stats=np.zeros(10,np.int32)
    start=time.perf_counter()
    ret=f(len(p),len(o),len(n),nc,*(x.ctypes.data for x in (p,a,v,o,n)),stack.shape[1]-1,stack.ctypes.data,len(stack),base.ctypes.data,limit,stats.ctypes.data,patches.ctypes.data)
    if ret:raise RuntimeError('junction error')
    info=dict(before=int(stats[0]),acceptedFits=int(stats[1]),remaining=int(stats[2]),
              repartitionedPairs=int(stats[3]),qualityBefore=int(stats[4]),qualityFits=int(stats[5]),qualityAfter=int(stats[6]),relaxedColumns=int(stats[7]),seconds=time.perf_counter()-start,
              moved=int(np.any(old!=p,axis=1).sum()),maxMove=float(np.linalg.norm(old-p,axis=1).max()))
    print('junction',info,flush=True)
    if not np.isfinite(p).all() or not np.array_equal(p[v[a[len(n)]:]],base[v[a[len(n)]:]]):raise ValueError('Boundary changed')
    if not all(np.array_equal(a,b) for a,b in zip(before,boundary_nodes())):
        raise ValueError("Patch vertices changed")
    if not (np.all(o[:len(n)]<n) and int(max(o.max(),n.max(initial=-1)))+1==nc):
        raise ValueError("Invalid owner or neighbour after repair")
    if stats[3]:
        import columns
        columns.output(dest/'constant/polyMesh',a,v,o,n,[b['nFaces'] for b in m['patches']])
    compact(dest/'constant/polyMesh',m,p,np.ones(len(p),bool))
    return info,p
