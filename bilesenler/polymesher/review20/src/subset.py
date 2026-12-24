from pathlib import Path
import numpy as np,collections
from foam_binary import read_binary_polymesh
from pm_gate import read_set
P=Path(__file__).resolve().parents[1]
src=P.parent/'review19/19'
raw=src/'diagnostic/constant/polyMesh'
def read():
    return read_binary_polymesh(raw,mapped=True)
def run():
    m=read()
    o,n,a,v=[m[k] for k in ('owner','neighbour','offsets','conn')]
    hot=np.loadtxt(src/'combined.csv',dtype=np.int32,delimiter=',',skiprows=1)[:,0].copy()
    levels=np.load(src/'levels.npy')
    mask=np.zeros(len(levels),bool);mask[hot]=True
    def expand():
        flags=mask[o];flags[:len(n)]|=mask[n]
        return np.flatnonzero(flags).astype(np.int32)
    for i in range(4):
        f=expand()
        print(i,len(f),mask.sum(),sum(f>=len(n)))
        if i==0:
            fi=f[f<len(n)]
            z=np.load(P.parent/'review19/work/refineStats.npz')
            for label,ids in [('any',fi),('tet',np.intersect1d(fi,read_set(raw/'sets/lowQualityTetFaces')[1])),('angle',np.intersect1d(fi,z['f'][z['r']>=65]))]:
                u=o[ids];w=n[ids];left=ids-1;right=ids+1
                multi=((o[left]==u)&(n[left]==w))|((o[right]==u)&(n[right]==w))
                print(label,'size',len(ids),'multi',sum(multi),'levels',collections.Counter(np.abs(levels[u].astype(int)-levels[w])).most_common(6),'degree',np.bincount(a[ids+1]-a[ids])[:20])
        if i==2:active=np.flatnonzero(mask).astype(np.int32)
        if i==3:break
        mask[o[f]]=True;mask[n[f[f<len(n)]]]=True
    cells=np.flatnonzero(mask).astype(np.int32)
    fi=f[f<len(n)]
    idx=np.full(len(levels),-1,np.int32);idx[cells]=np.arange(len(cells))
    O=idx[o[f]];N=idx[n[fi]]
    A=np.r_[0,np.cumsum(a[f+1]-a[f],dtype=np.int32)].astype(np.int32)
    V=v[np.repeat(a[f]-A[:-1],np.diff(A))+np.arange(A[-1])]
    nodes,conn=np.unique(V,return_inverse=True);conn=conn.astype(np.int32)
    deg=np.bincount(v,minlength=len(m['points']))[nodes].astype(np.int32)
    flags=np.zeros(len(cells),np.int32);flags[idx[active]]=1;flags[idx[hot]]=2
    np.savez(P/'work/sub.npz',p=m['points'][nodes],a=A,v=conn,o=O,n=N,lv=levels[cells].astype(np.int32),flag=flags,cells=cells,f=f,nodes=nodes,degree=deg)
if __name__=='__main__':run()
