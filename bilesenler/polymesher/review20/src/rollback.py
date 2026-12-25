from opt import *
b,z=sub(False)
V0,mask0,_,F0=measure(b)
e=np.load(P/'work/final.npz')
p0,a0,v0,o0,n0,_,_,lv,base=b
m,keep,_,_=apply(dict(points=p0,owner=o0,neighbour=n0,conn=v0,offsets=a0,patches=[]),e['lo'],e['hi'],e['z'])
p,a,v,o,n=[m[k]for k in ('points','offsets','conn','owner','neighbour')]
row,ids=adjacency(o,n,len(lv))
x=[p,a,v,o,n,row,ids,lv,base]
_,_,_,static=measure(x)
move=np.load(P/'work/polished.npz')
p[move['index']]=move['xyz']
for turn in range(30):
    _,mask,_,bits=measure(x)
    bad=(base>0)&((mask&~mask0)>0)
    print('new',sum(bad),flush=True)
    new=np.flatnonzero((bits&56)&(~static))
    print('new critical',len(new))
    if not bad.any() and not len(new):break
    issue=(mask&~mask0)*(base>0)
    affected=set(np.flatnonzero((issue&12)>0))
    for f in np.flatnonzero((bits&3)&(issue[o[:len(n)]]|issue[n])):
        affected.update([o[f],n[f]])
    for f in new:affected.update([o[f],n[f]])
    free=set()
    for c in affected:
        for f in ids[row[c]:row[c+1]]:free.update(v[a[f]:a[f+1]])
    k=np.array(sorted(free),int)
    if not np.any(p[k]!=p0[k]):break
    p[k]=p0[k]
if not bad.any() and not len(new):
    moved=np.flatnonzero(np.any(p0!=p,axis=1)).astype(np.int32)
    np.savez(P/'work/step7.npz',index=moved,xyz=p[moved])
    print('accepted',len(moved))
