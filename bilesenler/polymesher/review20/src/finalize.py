from opt import *
from replay20 import data,check
import json,csv
def finalize():
    orig,z=sub(False)
    V0,M0,D0,B0=measure(orig)
    e=np.load(P/'work/final.npz')
    lo,hi,ed=e['lo'],e['hi'],e['z']
    move=np.load(P/'work/step7.npz')
    pv=move['index'];xyz=move['xyz']
    p,a,v,o,n,_,_,lv,flag=orig
    m,keep,_,_=apply(dict(points=p,owner=o,neighbour=n,offsets=a,conn=v,patches=[]),lo,hi,ed)
    assert np.array_equal(keep,np.arange(len(p)))
    m['points'][pv]=xyz
    O,N=m['owner'],m['neighbour']
    row,ids=adjacency(O,N,len(lv))
    final=[m[k]for k in ('points','offsets','conn','owner','neighbour')]+[row,ids,lv,flag]
    V,M,D,B=measure(final)
    edits=ed.copy()
    for t in edits:
        for ring in decode(t):ring[:]=z['nodes'][ring]
    assert np.all(z['f'][hi-1]==z['f'][lo]+hi-lo-1)
    assert not np.any(lv[o[lo]]==1) and not np.any(lv[n[lo]]==1)
    np.savez_compressed(data/'repair.npz',lo=z['f'][lo],hi=z['f'][hi-1]+1,edits=edits,nodes=z['nodes'][pv],xyz=xyz)
    h=flag==2;touched=np.zeros(len(flag),bool);touched[o[lo]]=True;touched[n[lo]]=True
    moved=np.zeros(len(p),bool);moved[pv]=True
    changed=np.flatnonzero(np.add.reduceat(moved[v],a[:-1])>0)
    assert changed.max()<len(n)
    assert np.all((o[changed]>=0)&(n[changed]>=0))
    verts=np.unique(np.r_[o[changed],n[changed]])
    assert (lv[verts]!=1).all() and np.all(flag[verts]>0)
    assert (np.bincount(v,minlength=len(p))[pv]==z['degree'][pv]).all()
    movedC=np.isin(np.arange(len(lv)),verts)
    assert np.all(M0[h]==15)
    q=V/V0-1
    delta=np.array([len(list(decode(t)))for t in ed])+lo-hi
    result=dict(step=7,interfaces=len(lo),newFaces=int(sum(delta[delta>0])),removedFaces=int(-sum(delta[delta<0])),topologyTargets=int(sum(h&touched)),moved=len(pv),affectedTargets=int(sum(h&(movedC|touched))),volumeChange=[q.min(),q.max()],reviewed=int(sum(h)),remaining=int(sum(h&(M==15))),newConflicts=int(sum((M0!=15)&(M==15)&(flag>0))),clearedAll=int(sum(h&(M==0))),classified=np.bincount(M[h],minlength=16).tolist(),maxMove=float(np.linalg.norm(xyz-p[pv],axis=1).max()))
    print(result)
    (data/'change.json').write_text(json.dumps(result,indent=2))
    with (data/'targets.csv').open('w',newline='')as f:
        w=csv.writer(f);w.writerow('cell level interfaceChanged verticesMoved mask19 mask20 tet20 angle65_20 lowDet20 concave20 det19 det20 relVolumeChange'.split())
        for i in np.flatnonzero(h):w.writerow([z['cells'][i],lv[i],int(touched[i]),int(movedC[i]),M0[i],M[i],*(int((M[i]&b)>0) for b in (1,2,4,8)),D0[i],D[i],q[i]])
    with (data/'interfaces.csv').open('w',newline='')as f:
        w=csv.writer(f);w.writerow('start19 stopExclusive19 owner neighbour ownerLevel neighbourLevel netFaces'.split())
        for l,r,d in zip(lo,hi,delta):w.writerow([z['f'][l],z['f'][r-1]+1,z['cells'][o[l]],z['cells'][n[l]],lv[o[l]],lv[n[l]],d])
if __name__=='__main__':finalize()
