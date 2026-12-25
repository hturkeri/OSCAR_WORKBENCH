from opt import *
b,z=sub(False)
V0,mask0,_,_=measure(b)
e=np.load(P/'work/final.npz')
p0,a0,v0,o0,n0,_,_,lv,base=b
m,keep,_,_=apply(dict(points=p0,owner=o0,neighbour=n0,conn=v0,offsets=a0,patches=[]),e['lo'],e['hi'],e['z'])
p,a,v,o,n=[m[k]for k in ('points','offsets','conn','owner','neighbour')]
row,ids=adjacency(o,n,len(lv))
flag=base.copy()
x=[p,a,v,o,n,row,ids,lv,flag]
move=np.load(P/'work/beforefix.npz')
p[move['index']]=move['xyz']
degree=np.bincount(v0,minlength=len(p))
cloud=np.repeat(np.arange(len(o),dtype=np.int32),np.diff(a))
fan=cloud[np.argsort(v,kind='stable')]
ix=np.r_[0,np.cumsum(np.bincount(v,minlength=len(p)))].astype(np.int32)
fn=lib.relax;fn.argtypes=[ct.c_int]*2+[ct.c_void_p]*9+[ct.c_int]+[ct.c_void_p]*5+[ct.c_int,ct.c_void_p]
for mode in (99,100,101):
    flag[:]=base
    _,mask,_,bits=measure(x)
    bad=(base>0)&((mask0&2)==0)&((mask&2)>0)
    print('side effects',bad.sum(),flush=True)
    if not bad.any():break
    flag[bad]=3
    take=np.zeros(len(o),bool)
    take[:len(n)]=((bits&2)>0)&(bad[o[:len(n)]]|bad[n])
    if mode>=100:take[:len(n)]=bad[o[:len(n)]]|bad[n]
    nodes=np.unique(v[take[cloud]])
    nodes=nodes[degree[nodes]==z['degree'][nodes]]
    log=np.zeros(8,np.int32)
    k=fn(len(n),len(lv),*ptr(x),len(nodes),*ptr([nodes,ix,fan,p0,V0]),mode,log.ctypes.data)
    print('moves',k,log,flush=True);assert k>=0
    moved=np.flatnonzero(np.any(p0!=p,axis=1)).astype(np.int32)
    np.savez(P/'work/step7.npz',index=moved,xyz=p[moved])
