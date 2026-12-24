"""Apply verified polyhedral interface edits to a clean stage 19 case."""
from pathlib import Path
import numpy as np
if __package__:
    from .patch import apply,decode
    from .pm_gate import digest
    from .foam_binary import read_binary_polymesh
    from .flow import setup
else:
    from patch import apply,decode
    from pm_gate import digest
    from foam_binary import read_binary_polymesh
    from flow import setup
import tempfile,sys,shutil,hashlib,json,re
from collections import Counter
P=Path(__file__).resolve().parents[1]
data=P/'20'
expected='cbd0e1e14c3e35483fae03e95d99bb0c42c1c49b89c32e7970e9150e88155c8a'
def check(test,msg):
    if not test:raise ValueError(msg)
def border(rings):
    tally=Counter()
    for ring in rings:
        p=ring[-1]
        for k in ring:
            tally[min(p,k),max(p,k)]+=1 if p<k else -1;p=k
    return {e:k for e,k in tally.items() if k}
def build(src):
    src=src/'diagnostic/constant/polyMesh'
    check(sys.byteorder=='little' and digest(src)==expected,'Stage 19 input SHA-256 mismatch')
    old=read_binary_polymesh(src,mapped=True)
    a=old['offsets'];v=old['conn']
    with np.load(data/'repair.npz',allow_pickle=False)as z:
        lo,hi,ed,nodes,xyz=(z[k] for k in ('lo','hi','edits','nodes','xyz'))
    check(np.all(hi[:-1]<=lo[1:]) and np.all(lo<hi) and lo[0]>=0 and hi[-1]<=len(old['neighbour']),'Invalid ranges')
    for i,j,t in zip(lo,hi,ed):
        before=[v[a[f]:a[f+1]].tolist() for f in range(i,j)]
        after=list(decode(t.tolist()))
        check(after and border(before)==border(after),'Interface perimeter mismatch')
        check(set(sum(before,[]))==set(sum(after,[])),'Interface node change')
    m,keep,_,_=apply(old,lo,hi,ed)
    check(np.array_equal(keep,np.arange(len(old['points']),dtype=np.int32)),'Unexpected node removal')
    check(np.all(np.diff(nodes)>0) and nodes[0]>=0 and nodes[-1]<len(keep) and xyz.shape==(len(nodes),3) and np.isfinite(xyz).all(),'Invalid node patch')
    m['points'][nodes]=xyz
    n0=len(old['neighbour']);n1=len(m['neighbour'])
    check(np.array_equal(old['owner'][n0:],m['owner'][n1:]) and np.array_equal(v[a[n0]:],m['conn'][m['offsets'][n1]:]),'Boundary change')
    check(not np.isin(v[a[n0]:],nodes).any(),'Boundary node moved')
    return m,(src/'boundary').read_bytes()
def chunks(m,raw):
    for name,kind,keys in [('points','vectorField',['points']),('faces','faceCompactList',['offsets','conn']),('owner','labelList',['owner']),('neighbour','labelList',['neighbour'])]:
        head=('FoamFile\n{\n    version 2.0;\n    format binary;\n    arch "LSB;label=32;scalar=64";\n    class '+kind+';\n    location "constant/polyMesh";\n    object '+name+';\n}\n\n').encode()
        parts=[head]
        for key in keys:
            a=m[key];parts.extend([f'{len(a)}('.encode(),memoryview(a).cast('B'),b')\n'])
        yield name,parts
    it=iter(m['patches'])
    body,n=re.subn(rb'(\bstartFace\s+)\d+',lambda h:h[1]+str(next(it)['startFace']).encode(),raw)
    check(n==len(m['patches']),'Invalid boundary dictionary')
    yield 'boundary',[body]
def signature(buffers):
    H=hashlib.sha256()
    for name,parts in buffers:
        H.update(f'{name}:{sum(map(len,parts))}:'.encode())
        for p in parts:H.update(p)
    return H.hexdigest()
def verified(src):
    ref=json.loads((data/'after.json').read_text())['sha256']
    m,b=build(src);sha=signature(chunks(m,b))
    check(sha==ref,'Result digest mismatch')
    return m,b,sha

def write_verified(src,dest,result):
    check(not dest.exists(),'Destination must be new')
    m,b,sha=result
    check(sha==json.loads((data/'after.json').read_text())['sha256'],'Result digest mismatch')
    dest.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(dir=dest.parent) as tmp:
        new=Path(tmp)/'20';case=new/'diagnostic';out=case/'constant/polyMesh';out.mkdir(parents=True)
        for name,parts in chunks(m,b):
            with (out/name).open('xb')as f:f.writelines(parts)
        check(digest(out)==sha,'Written digest mismatch')
        setup(case)
        if (src/'levels.npy').is_file():
            check(hashlib.sha256((src/'levels.npy').read_bytes()).hexdigest()=='fc4c776f5385c043cdb1a4bdbb36862d2d06dff5affdb35d836b4350ac484fe9','Wrong layer data')
            shutil.copyfile(src/'levels.npy',new/'levels.npy')
        for name in ('after.json','change.json','targets.csv'):shutil.copyfile(data/name,new/name)
        new.rename(dest)

def run(src,dest=None):
    if dest:check(not dest.exists(),'Destination must be new')
    result=verified(src)
    if dest:write_verified(src,dest,result)
    print('Replay OK',result[2])
if __name__=='__main__':run(*map(Path,sys.argv[1:]))
