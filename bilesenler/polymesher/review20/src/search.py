from subset import *
import ctypes as ct
from patch import decode,apply
def adjacency(o,n,count):
    ix=np.r_[o[o>=0],n[n>=0]]
    ids=np.r_[np.flatnonzero(o>=0),np.flatnonzero(n>=0)].astype(np.int32)
    row=np.r_[0,np.cumsum(np.bincount(ix,minlength=count))].astype(np.int32)
    return row,ids[np.argsort(ix,kind='stable')]
def solve():
    z=dict(np.load(P/'work/sub.npz'))
    o,n,v,a,p,lv,flag=[z[k]for k in ('o','n','v','a','p','lv','flag')]
    row,ids=adjacency(o,n,len(lv))
    k=len(n)
    cut=np.r_[0,np.flatnonzero((o[1:k]!=o[:k-1])|(n[1:]!=n[:-1]))+1,k].astype(np.int32)
    lo,hi=cut[:-1],cut[1:]
    use=(o[lo]>=0)&(n[lo]>=0)&(flag[o[lo]]>0)&(flag[n[lo]]>0)
    lo,hi=lo[use],hi[use]
    main=(flag[o[lo]]==2)|(flag[n[lo]]==2)
    order=np.argsort(~main,kind='stable')
    lo,hi=lo[order],hi[order]
    edits=np.zeros((len(lo),48),np.int32);c=np.zeros(5,np.int32)
    fun=ct.CDLL(str(P/'src/search.dll')).search
    fun.argtypes=[ct.c_int]*2+[ct.c_void_p]*9+[ct.c_int]+[ct.c_void_p]*4+[ct.c_int]*2+[ct.c_double]
    count=fun(k,len(lv),*(x.ctypes.data for x in (p,a,v,o,n,row,ids,lv,flag)),len(lo),*(x.ctypes.data for x in (lo,hi,edits,c)),48,4,.14)
    print(count,c)
    assert count==sum(edits[:,0]>0)
    ix=np.flatnonzero(edits[:,0]);ix=ix[np.argsort(lo[ix])]
    e=edits[ix];L=lo[ix];H=hi[ix]
    dif=np.array([len(list(decode(t)))for t in e])+L-H
    touch=(flag[o[L]]==2)|(flag[n[L]]==2)
    print('delta',dif.sum(),'primary',sum(touch),collections.Counter(dif.tolist()),'cells',sum(flag[np.unique(np.r_[o[L],n[L]])]==2))
    np.savez(P/'work/changes.npz',lo=L,hi=H,z=e)
if __name__=='__main__':solve()
