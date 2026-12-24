import os,sys
sys.path.insert(0,os.path.dirname(os.path.abspath(__file__)))
from repair import *
def depth(m):
    o,n=m["owner"],m["neighbour"]
    d=np.full(max(o.max(),n.max())+1,4,dtype=np.int8)
    for p in m["patches"]:
        if p["type"]=="wall":
            i=p["startFace"]
            d[o[i:i+p["nFaces"]]]=1
    for level in (1,2):
        a=o[:len(n)]
        x=d[a]==level
        y=d[n]==level
        d[n[x&(d[n]==4)]]=level+1
        d[a[y&(d[a]==4)]]=level+1
    return d

def dist(x):
    return dict(zip(*[a.tolist() for a in np.unique(x,return_counts=True)]))
def probe(case,report):
    m=foam_binary.read_binary_polymesh(case)
    d=depth(m)
    o,n,a,v,p=[m[k] for k in ('owner','neighbour','offsets','conn','points')]
    l=len(n)
    s=d[o[:l]]==d[n]
    h=np.diff(a)
    dup=(o[1:l]==o[:l-1])&(n[1:]==n[:-1])
    counts=np.bincount(o[:l][1:][dup],minlength=len(d))+np.bincount(n[1:][dup],minlength=len(d))
    r=json.loads(report.read_text())
    def ids(key):
        return np.array(pm_gate.read_set(report.parent/r['sets'][key]['file'])[1] if key in r["sets"] else [],dtype=int)
    bad=ids('concaveCells')
    print('concave',dist(d[bad]))
    for i in range(1,5):
        f=(d[o[:l]]==i)&s
        print(i,'equal depth',f.sum(),dist(h[:l][f]),'multi',dup[f[1:]].sum(),'bad multi',dist(counts[bad[d[bad]==i]]))
    for k in ('lowQualityTetFaces','concaveFaces'):
        b=ids(k);y=b[b<l]
        print(k,len(b),'bnd',len(b)-len(y),'depth',dist(10*d[o[y]]+d[n[y]]),'vertices',dist(h[b]))
    for c in bad[:3]:
        fs=np.r_[np.flatnonzero(o==c),np.flatnonzero(n==c)]
        print('cell',c,[(int(i),int(n[i] if o[i]==c else o[i]) if i<l else -1,int(h[i])) for i in fs])
if __name__=='__main__':
    probe(sys.argv[1],next(Path(sys.argv[2]).glob('*/report.json')))
