import sys,time
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from repair import foam_binary,np,chains
from layer_header import read
from sweep import trace
def test(src):
    src=Path(src)
    bl=read(src/'bl_kayit.json')
    depth=bl['istek']['n']
    m=foam_binary.read_binary_polymesh(str(src))
    a,v=m['offsets'],m['conn']
    wall=np.zeros(len(m['owner']),bool)
    ids=[]
    for b in m['patches']:
        if b['name'] not in bl['yamalar']:continue
        i=b['startFace'];j=i+b['nFaces']
        ids.append(v[a[i]:a[j]])
        wall[i:j]=True
    start=time.perf_counter()
    s=trace(m,depth,wall,np.unique(np.concatenate(ids)))
    print(src,len(s),depth,time.perf_counter()-start,flush=True)
    assert len(s) and len(np.unique(s))==s.size
    if depth<=5:
        old=chains(m,depth,bl['yamalar'])
        assert np.array_equal(s,old)
        print('NumPy == C++',flush=True)
if __name__=='__main__':
    for src in sys.argv[1:]:test(src)
