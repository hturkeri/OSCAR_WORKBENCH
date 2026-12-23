from opt import *
def moved(step):
    x,z=sub()
    move=np.load(P/f'work/step{step}.npz')
    x[0][move['index']]=move['xyz']
    return x,z
def merge(step):
    x,z=moved(step)
    p,a,v,o,n,row,ids,lv,flag=x
    u=(o[:len(n)]>=0)&(n>=0)&(flag[o[:len(n)]]>0)&(flag[n]>0)
    e=np.load(P/'work/changes.npz')
    # Only untouched, adjacent faces of an original pair are eligible.
    length=np.array([len(list(decode(t)))for t in e['z']],np.int32)
    shift=np.r_[0,np.cumsum(length+e['lo']-e['hi'])]
    first=e['lo']+shift[:-1]
    oldIndex=np.arange(len(n))-shift[np.searchsorted(first,np.arange(len(n)),side='right')]
    for start,count in zip(first,length):u[start:start+count]=False
    lo=np.flatnonzero((o[:len(n)-1]==o[1:len(n)])&(n[:-1]==n[1:])&u[:-1]&u[1:]).astype(np.int32)
    hi=lo+2
    edits=np.zeros((len(lo),48),np.int32);c=np.zeros(5,np.int32)
    fun=ct.CDLL(str(P/'src/merge.dll')).mergepairs
    fun.argtypes=[ct.c_int]*2+[ct.c_void_p]*9+[ct.c_int]+[ct.c_void_p]*4+[ct.c_int]*2+[ct.c_double]
    count=fun(len(n),len(lv),*ptr(x),len(lo),*ptr([lo,hi,edits,c]),48,1,.035)
    print(count,c)
    assert count==sum(edits[:,0]>0)
    use=edits[:,0]>0
    base=oldIndex[lo[use]].astype(np.int32)
    assert (oldIndex[lo[use]+1]==base+1).all()
    print('net',len(n)-count-len(z['n']))
    A=np.r_[e['lo'],base];B=np.r_[e['hi'],base+2];Z=np.vstack((e['z'],edits[use]))
    order=np.argsort(A)
    np.savez(P/'work/final.npz',lo=A[order],hi=B[order],z=Z[order])
if __name__=='__main__':merge(int(sys.argv[1]))
