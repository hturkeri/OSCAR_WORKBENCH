"""Identify complete swept point columns and measure the change of each step."""
import numpy as np
def chains(m,depth_count=3,patches=None):
    o,n,a,v,p=[m[k] for k in ('owner','neighbour','offsets','conn','points')]
    l=len(n)
    wall=np.zeros(len(o),bool)
    for patch in m['patches']:
        if (patch['name'] in patches if patches else patch['type']=='wall'):
            start=patch['startFace']
            wall[start:start+patch['nFaces']]=True
    if not wall.any():return np.empty((0,depth_count+1),np.int32)
    h=np.diff(a)
    layer=np.full(len(p),-1,np.int32)
    def vertices(mask):
        idx=np.flatnonzero(mask)
        offsets=np.cumsum(h[idx],dtype=np.int64)
        return np.repeat(np.int64(a[idx])+h[idx]-offsets,h[idx])+np.arange(offsets[-1]) if len(idx) else np.empty(0,np.int64)
    layer[v[vertices(wall)]]=0
    if depth_count>5:
        from sweep import trace
        return trace(m,depth_count,wall,np.flatnonzero(layer==0))
    cells=np.zeros(int(max(o.max(),n.max(initial=-1)))+1,bool)
    cells[o[wall]]=True
    stack=np.flatnonzero(layer==0).astype(np.int32)[:,None]
    for k in range(depth_count):
        mask=cells[o]
        mask[:l]|=cells[n]
        idx=vertices(mask)
        if not len(idx):return np.empty((0,depth_count+1),np.int32)
        nextidx=idx+1
        nextidx[np.cumsum(h[mask])-1]=a[:-1][mask]
        x,y=v[idx],v[nextidx]
        enters=(layer[x]==k)&(layer[y]<0)
        leaves=(layer[y]==k)&(layer[x]<0)
        s=np.r_[x[enters],y[leaves]]
        t=np.r_[y[enters],x[leaves]]
        f=np.full(len(p),-1,np.int32); b=f.copy()
        # Split side quads introduce diagonals. Propagate unique assignments
        # from either side; do not guess if the assignment stays ambiguous.
        keys=np.unique(s.astype(np.int64)*len(p)+t)
        u,w=keys//len(p),keys%len(p)
        for _ in range(20):
            if not len(u):break
            sel=(np.bincount(u)[u]==1)|(np.bincount(w)[w]==1)
            if not sel.any():break
            x,y=u[sel],w[sel]
            one=(np.bincount(x)[x]==1)&(np.bincount(y)[y]==1)
            if not one.any():break
            f[x[one]]=y[one];b[y[one]]=x[one]
            remain=(f[u]<0)&(b[w]<0)
            u,w=u[remain],w[remain]
        src=stack[:,-1]
        good=(f[src]>=0)&(b[f[src]]==src)
        stack=np.column_stack((stack[good],f[src[good]]))
        layer[t]=k+1
        linked=mask[:l]&~(cells[o[:l]]&cells[n])
        after=np.zeros_like(cells)
        after[o[:l][linked]]=True;after[n[linked]]=True
        after[cells]=False
        cells=after
    return stack

def measure(stack,p,q):
    a=np.diff(p[stack],axis=1)
    b=np.diff(q[stack],axis=1)
    if not len(a):return {}
    proj=np.sum(a*b,axis=2)/np.sum(a*a,axis=2)
    ratios=np.linalg.norm(b,axis=2)/np.linalg.norm(a,axis=2)
    growth=ratios[:,1:]/ratios[:,:-1]
    return dict(minRelativeGrowth=growth.min(axis=0).tolist(),maxRelativeGrowth=growth.max(axis=0).tolist(),
        p99GrowthChange=np.percentile(abs(growth-1),99,axis=0).tolist(),
        columns=len(stack),inversions=int((proj<=0).sum()),
        minProjection=proj.min(axis=0).tolist(),maxProjection=proj.max(axis=0).tolist(),
        maxLengthChange=np.max(abs(ratios-1),axis=0).tolist(),
        p99LengthChange=np.percentile(abs(ratios-1),99,axis=0).tolist())
if __name__=="__main__":
    import sys,os
    sys.path.insert(0,os.getcwd())
    from repair import foam_binary
    m=foam_binary.read_binary_polymesh(sys.argv[1])
    stack=chains(m)
    for case in sys.argv[2:]:
        print(case,measure(stack,m['points'],foam_binary.read_binary_polymesh(case)['points']))
