"""Check boundary changes against the matching step-6 outputs, when available."""
import sys,json
from pathlib import Path
root=Path(__file__).resolve().parent
sys.path.insert(0,str(root))
from repair import np,foam_binary,pm_gate
from collections import Counter

def patch_check(name):
    path=root/name
    prior=root.parent/'review6'/name
    def read(folder):
        data=json.loads((folder/'repair.json').read_text())
        assert pm_gate.digest(folder/'constant/polyMesh')==data['report']['sha256']
        return data,foam_binary.read_binary_polymesh(str(folder))
    old,x=read(prior)
    new,y=read(path)
    assert old['cells']==new['cells']
    assert new['report']['status']=='PASS'
    assert old['report']['sets']['concaveCells']['count']==new['junction']['before']
    assert not new['junction']['remaining']
    for key in ('points','conn','owner','neighbour'):
        assert x[key].shape==y[key].shape
    def loop(mesh,i):
        return mesh['conn'][mesh['offsets'][i]:mesh['offsets'][i+1]].tolist()
    def perimeter(mesh,changed):
        area=0.
        edges=Counter()
        for i in changed:
            ids=loop(mesh,i)
            for a,b in zip(ids,ids[1:]+ids[:1]):
                if edges[b,a]:edges[b,a]-=1
                else:edges[a,b]+=1
            q=mesh['points'][ids]
            v=q-q.mean(axis=0)
            n=np.cross(v,np.roll(v,-1,axis=0))
            norm=n.sum(axis=0)
            # Use the area-weighted centre of a triangle fan as in checkMesh.
            ctr=q.mean(axis=0)+np.average(v+np.roll(v,-1,axis=0),axis=0,weights=np.linalg.norm(n,axis=1))/3
            assert (np.cross(q-ctr,np.roll(q-ctr,-1,axis=0))@norm>0).all()
            assert abs(v@norm).max()<1e-10*np.linalg.norm(norm)
            area+=np.linalg.norm(norm)*.5
        return +edges,area
    changed_total=0
    for a,b in zip(x['patches'],y['patches']):
        for k in ['type','name','nFaces','startFace']:assert a[k]==b[k]
        start=a['startFace'];end=start+a['nFaces']
        changed=[i for i in range(start,end) if loop(x,i)!=loop(y,i)]
        if changed:
            e1,s1=perimeter(x,changed);e2,s2=perimeter(y,changed)
            assert e1==e2 and abs(s1-s2)<1e-12*s1
            print(name,a['name'],'changed',len(changed),'faces, total area',s1,s2)
            changed_total+=len(changed)
        i=np.unique(x['conn'][x['offsets'][start]:x['offsets'][end]])
        j=np.unique(y['conn'][y['offsets'][start]:y['offsets'][end]])
        assert np.array_equal(i,j) and np.array_equal(x['points'][i],y['points'][j])
    assert changed_total==2*new['junction']['repartitionedPairs']
    assert np.sum(np.any(x['points']!=y['points'],axis=1))==new['junction']['moved']
    print(name,'unchanged point, face and cell counts, boundary coordinates and perimeters OK')
if __name__=='__main__':
    for name in ['wide','wide3']:patch_check(name)
