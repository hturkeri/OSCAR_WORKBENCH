import sys,os
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from repair import np,foam_binary,chains,measure,ctypes,pm_gate,D,time,json,shutil
from topology import remesh
import columns,re

def compact(d,m,p,used):
    subset=p[used]
    old=d/'points'
    hdr=old.read_bytes()[:4096]
    hdr=hdr[:hdr.index(b'}')+1]
    old.write_bytes(hdr+b'\n\n'+str(len(subset)).encode()+b'\n('+subset.tobytes()+b')\n')
    if not used.all():
        ix=np.cumsum(used,dtype=np.int32)-1
        columns.output(d,m['offsets'],ix[m['conn']],m['owner'],m['neighbour'],[b['nFaces'] for b in m['patches']])
        for key in ['owner','neighbour']:
            raw=(d/key).read_bytes()
            pos=raw.index(b'}')
            (d/key).write_bytes(re.sub(rb'nPoints:\d+',b'nPoints:'+str(len(subset)).encode(),raw[:pos])+raw[pos:])
    return len(subset)

def finish(d,m,orig,stack,limit):
    p=m['points']
    bnd=np.unique(m['conn'][m['offsets'][len(m['neighbour'])]:])
    info=remesh(m,stack,d,orig)
    print('trial',info,flush=True)
    m=foam_binary.read_binary_polymesh(str(d))
    a,v,o,n=[m[k] for k in ('offsets','conn','owner','neighbour')]
    if not np.array_equal(bnd,np.unique(v[a[len(n)]:])):raise ValueError('Boundary topology lost a point')
    if not np.all(o[:len(n)]<n):raise ValueError('Face ordering')
    dll=ctypes.CDLL(str(D/'convex.dll'))
    f=dll.project
    I=ctypes.c_int;P=ctypes.c_void_p
    f.argtypes=[I]*4+[P]*5+[I,ctypes.c_double,ctypes.c_double,P,I,I,P]
    remaining=f(len(p),len(o),len(n),info['cells'],*(x.ctypes.data for x in [p,a,v,o,n]),-1,limit,.0002,
                stack.ctypes.data,len(stack),stack.shape[1]-1,orig.ctypes.data)
    if remaining<0 or not np.isfinite(p).all():raise RuntimeError('Local optimization failed')
    if not np.array_equal(orig[bnd],p[bnd]):raise ValueError('Boundary changed')
    used=np.zeros(len(p),bool);used[v]=True
    if not used[stack].all() or int((~used).sum())!=info['collapsed']:raise ValueError('Point count mismatch')
    info['points']=compact(d,m,p,used)
    info['remaining']=remaining
    return info
