from opt import *
import json
def report():
    base,z=sub(False)
    v0,m0,d0,f0=measure(base)
    x,z=sub()
    move=np.load(P/'work/step7.npz')
    x[0][move['index']]=move['xyz']
    _,inter,_,_=measure(x)
    e=np.load(P/'work/final.npz')
    p,a,v,o,n,_,_,lv,flag=base
    box,keep,_,_=apply(dict(points=p,owner=o,neighbour=n,offsets=a,conn=v,patches=[]),e['lo'],e['hi'],e['z'])
    row,ids=adjacency(box['owner'],box['neighbour'],len(lv))
    y=[x[0]]+[box[k]for k in ('offsets','conn','owner','neighbour')]+[row,ids,lv,flag]
    v1,m1,d1,f1=measure(y)
    def summarize(before,after):
        return {key:{'lost':int(sum((flag>0)&((before&i)>0)&((after&i)==0))),'new':int(sum((flag>0)&((before&i)==0)&((after&i)>0)))}for i,key in [(1,'tet'),(2,'angle'),(4,'weak'),(8,'concave')]}
    h=flag==2
    r=dict(cells=int(sum(flag>0)),withNeighbours=len(flag),quality=summarize(m0,m1),byMerge=summarize(inter,m1),hotReintroducedByMerge=z['cells'][h&(m1==15)&(inter!=15)].tolist(),angle65Full=53982+int(sum((f1&2)>0))-int(sum((f0&2)>0)),minVolume=float(v1.min()),targetAngleCells=int(sum(h&((m1&2)>0))),targetTetCells=int(sum(h&((m1&1)>0))),targetWeak=int(sum(h&((m1&4)>0))),targetConcave=int(sum(h&((m1&8)>0))))
    print(r)
    (P/'20/guard.json').write_text(json.dumps(r,indent=2))
if __name__=='__main__':report()
