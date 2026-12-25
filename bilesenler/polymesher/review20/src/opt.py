from search import *
import sys,time
def sub(edit=True):
    z=dict(np.load(P/'work/sub.npz'))
    o,n,v,a,p,lv,flag=[z[k]for k in ('o','n','v','a','p','lv','flag')]
    if edit:
        e=np.load(P/'work/changes.npz')
        m=dict(points=p,owner=o,neighbour=n,conn=v,offsets=a,patches=[])
        m,keep,_,_=apply(m,e['lo'],e['hi'],e['z'])
        assert np.array_equal(keep,np.arange(len(p)))
        o,n,v,a=[m[k]for k in ('owner','neighbour','conn','offsets')]
    row,ids=adjacency(o,n,len(lv))
    return [p,a,v,o,n,row,ids,lv,flag],z
def ptr(arrays):
    for q in arrays:
        assert q.dtype in (np.int32,np.float64) and q.flags.c_contiguous
        yield q.ctypes.data
lib=ct.CDLL(str(P/'src/relax.dll'))
def measure(x):
    p,a,v,o,n,row,ids,lv,flag=x
    vol=np.zeros(len(lv));det=vol.copy();mask=np.zeros_like(lv);bits=np.zeros_like(n)
    fn=lib.measure;fn.argtypes=[ct.c_int]*2+[ct.c_void_p]*12
    assert fn(len(n),len(lv),*ptr(x[:7]+[flag,vol,det,mask,bits]))==0
    t=mask[flag==2];f=bits[(flag[o[:len(n)]]==2)|(flag[n]==2)]
    print('hot,weak,fold,tetF,angleF,concF,detmin',sum(t==15),sum((t&4)>0),sum((t&8)>0),sum((f&1)>0),sum((f&2)>0),sum((f&4)>0),min(det[flag==2]),flush=True)
    return vol,mask,det,bits
def optimize(steps,resume=0):
    b,z=sub(False)
    V0,_,_,_=measure(b);x,z=sub();p,a,v,o,n,row,ids,lv,flag=x;ref=p.copy()
    measure(x)
    base=np.bincount(z['v'],minlength=len(p))
    cloud=np.repeat(np.arange(len(o),dtype=np.int32),np.diff(a))
    fan=cloud[np.argsort(v,kind='stable')]
    ix=np.r_[0,np.cumsum(np.bincount(v,minlength=len(p)))].astype(np.int32)
    hot=flag[o]==2;hot[:len(n)]|=flag[n]==2
    nodes=np.unique(v[hot[cloud]])
    nodes=nodes[base[nodes]==z['degree'][nodes]]
    print('nodes',len(nodes))
    fn=lib.relax;fn.argtypes=[ct.c_int]*2+[ct.c_void_p]*9+[ct.c_int]+[ct.c_void_p]*5+[ct.c_int,ct.c_void_p]
    if resume:
        z0=np.load(P/f'work/step{resume-1}.npz')
        p[z0['index']]=z0['xyz']
        if resume%2:nodes=nodes[::-1].copy()
    for step in range(resume,steps):
        log=np.zeros(8,np.int32);clock=time.time()
        k=fn(len(n),len(lv),*ptr(x),len(nodes),*ptr([nodes,ix,fan,ref,V0]),min(step,1) if step<4 else step-2,log.ctypes.data)
        print(step,k,log,round(time.time()-clock,2),flush=True);assert k>=0
        measure(x)
        moved=np.flatnonzero(np.any(ref!=p,axis=1)).astype(np.int32)
        np.savez(P/f'work/step{step}.npz',index=moved,xyz=p[moved])
        nodes=nodes[::-1].copy()
if __name__=='__main__':optimize(*map(int,sys.argv[1:]))
