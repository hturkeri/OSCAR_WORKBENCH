import os,sys
sys.path.insert(0,os.getcwd())
from probe import *
from collections import Counter
def study(case):
 m=foam_binary.read_binary_polymesh(case)
 r=json.loads((Path(case)/'repair.json').read_text())['report']
 bad=np.array(pm_gate.read_set(Path(r['path']).parent/r['sets']['concaveCells']['file'])[1])
 d=depth(m)
 o,n,a,v,p=[m[k] for k in ('owner','neighbour','offsets','conn','points')]
 n=np.pad(n,(0,len(o)-len(n)),constant_values=-1)
 mask=np.isin(o,bad)|np.isin(n,bad)
 from collections import defaultdict
 cf=defaultdict(list)
 for j in np.flatnonzero(mask):
    cf[o[j]].append(j)
    cf[n[j]].append(j)
 dist=Counter()
 values=defaultdict(list)
 for c in bad:
    fs=cf[c];centres=[];norms=[]
    for i in fs:
        q=p[v[a[i]:a[i+1]]];u=q.mean(0);x=q-u;y=np.roll(x,-1,0)
        N=np.cross(x,y);w=np.linalg.norm(N,axis=1)
        centres.append(u+np.average(x+y,axis=0,weights=w)/3)
        norm=N.sum(0);norms.append(norm/np.linalg.norm(norm)*(1 if o[i]==c else -1))
    z=np.array(centres)
    dif=z[None,:,:]-z[:,None,:]
    val=(dif*np.array(norms)[:,None,:]).sum(2)/np.maximum(np.linalg.norm(dif,axis=2),1.e-40)
    np.fill_diagonal(val,-1)
    pair=[fs[j] for j in np.unravel_index(val.argmax(),val.shape)]
    tag=(int(d[c]),*[int(d[n[j]+o[j]-c]) if n[j]>=0 else 0 for j in pair])
    i,j=pair
    x=set(v[a[i]:a[i+1]].tolist());y=set(v[a[j]:a[j+1]].tolist())
    print("%6d %d %2d %d%d %7.4f %d/%d shared %d nb %d %d counts %d %d"%(c,d[c],len(fs),tag[1],tag[2],val.max(),len(x),len(y),len(x&y),o[i]+n[i]-c,o[j]+n[j]-c,len(cf.get(n[i]+o[i]-c,[])),len(cf.get(n[j]+o[j]-c,[]))))
    dist[tag]+=1
    values[tag].append(val.max())
 print([(k,n,np.round(np.percentile(values[k],[0,50,100]),5).tolist()) for k,n in dist.most_common()])
if __name__=='__main__':study(sys.argv[1])
