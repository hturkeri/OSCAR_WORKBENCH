"""Replay consecutive owner-neighbour groups, returning the original index of each surviving node."""
import numpy as np
def decode(z):
    i=1;end=z[0]
    while i<end:
        n=z[i];assert n>=3 and i+n<end
        ring=z[i+1:i+n+1]
        assert len(set(ring))==n
        yield ring
        i+=1+n
    assert i==end
def apply(m,lo,hi,z):
    p,a,v,o,n=(m[k]for k in ('points','offsets','conn','owner','neighbour'))
    assert len(z)==len(lo)==len(hi) and (lo[1:]>=hi[:-1]).all()
    assert (lo>=0).all() and (lo<hi).all() and hi[-1]<=len(n)
    L=np.array([sum(1 for _ in decode(t))for t in z],np.int32)
    change=int(np.sum(L+lo-hi))
    total=len(v)+int(np.sum(z[:,0]-1-L-(a[hi]-a[lo])))
    A=np.empty(len(o)+change+1,np.int32);V=np.empty(total,np.int32)
    O=np.empty(len(o)+change,np.int32);N=np.empty(len(n)+change,np.int32)
    src=dst=j=0
    def stream(end):
        nonlocal src,dst,j
        stop=dst+end-src;t=j+int(a[end]-a[src])
        A[dst:stop]=a[src:end]+(j-int(a[src]))
        V[j:t]=v[a[src]:a[end]]
        O[dst:stop]=o[src:end]
        N[dst:min(stop,len(N))]=n[src:min(end,len(n))]
        j=t;dst=stop;src=end
    starts=lo+np.r_[0,np.cumsum((L+lo-hi)[:-1])]
    for f,g,t in zip(lo.tolist(),hi.tolist(),z.tolist()):
        stream(f)
        if np.any(o[f:g]!=o[f]) or np.any(n[f:g]!=n[f]):raise ValueError('pair mismatch')
        for ring in decode(t):
            A[dst]=j;O[dst]=o[f];N[dst]=n[f]
            V[j:j+len(ring)]=ring;j+=len(ring);dst+=1
        src=g
    stream(len(o));A[-1]=j
    assert j==total and dst==len(O) and V.min()>=0 and V.max()<len(p)
    keep=np.zeros(len(p),bool);keep[V]=True
    mapping=np.cumsum(keep,dtype=np.int32)-1
    for i in range(0,len(V),3000000):V[i:i+3000000]=mapping[V[i:i+3000000]]
    return dict(points=p[keep],offsets=A,conn=V,owner=O,neighbour=N,patches=[dict(b,startFace=b['startFace']+change)for b in m['patches']]),np.flatnonzero(keep).astype(np.int32),starts,L

