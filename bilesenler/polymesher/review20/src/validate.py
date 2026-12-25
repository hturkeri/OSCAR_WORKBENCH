from replay20 import *
from concurrent.futures import ThreadPoolExecutor
import gzip,os,ctypes as ct
def paired(m):
    d=P.parent
    runtime=[ct.CDLL(str(d/k))for k in ('libwinpthread-1.dll','libgomp-1.dll','gmsh-4.15.dll')]
    paths=[os.add_dll_directory(str(k))for k in (d,Path('C:/Qt/Tools/mingw1310_64/bin'))]
    fn=ct.CDLL(str(P.parent/'review15k/src/audit.dll')).paired_audit
    fn.argtypes=[ct.c_int]*5+[ct.c_void_p]*7
    p,a,v,o,n=[m[k]for k in ('points','offsets','conn','owner','neighbour')]
    result=np.zeros(28);bad=np.zeros(len(o),np.uint8)
    check(fn(len(p),len(o),len(n),7371375,1,*(t.ctypes.data for t in (p,a,v,o,n,result,bad)))==0,'Native audit failed')
    keys='cells faces points negPyr negVol badCells overAngle overSkew angle skew openness tetFaces minVol volume tooFew order lowDet detMin lowWeight weightMin concave concaveFaces warpedFaces duplicates nonManifold misoriented regions repeated'.split()
    report={k:float(x) if k in ('angle','skew','openness','minVol','volume','detMin','weightMin') else int(x) for k,x in zip(keys,result)}
    print(report,flush=True)
    check(not np.any(bad) and report['regions']==1 and report['skew']<3.5 and not any(report[k]for k in ['negPyr','negVol','tooFew','order','overAngle','duplicates','nonManifold','misoriented']),'Mesh failed')
    return report
def pairs(m):
    o,n=m['owner'],m['neighbour']
    ix=np.r_[True,(n[1:]!=n[:-1])|(o[:len(n)-1]!=o[1:len(n)])]
    return o[:len(n)][ix],n[ix]
def write(name,parts):
    path=P/'work/check/constant/polyMesh'/name
    raw=name=='boundary'
    if not raw:path=path.with_suffix('.gz')
    if not path.exists():
        with (path.open('xb') if raw else gzip.open(path,'xb',compresslevel=5))as f:
            for item in parts:
                view=memoryview(item)
                for i in range(0,len(view),2097152):f.write(view[i:i+2097152])
    print(name,path.stat().st_size,flush=True)
    h=hashlib.sha256();g=hashlib.sha256()
    for a in parts:h.update(a)
    with (path.open('rb') if raw else gzip.open(path,'rb'))as f:
        for chunk in iter(lambda:f.read(4194304),b''):g.update(chunk)
    check(h.digest()==g.digest(),'Compressed file mismatch')
def main():
    base=P.parent/'review19/19'
    m,b=build(base)
    A,B=pairs(m)
    u,w=pairs(read_binary_polymesh(base/'diagnostic',mapped=True))
    check(np.array_equal(A,u)and np.array_equal(B,w),'Neighbour pairs changed')
    count=len(u);del A,B,u,w
    h=signature(chunks(m,b));print(count,h,flush=True)
    case=P/'work/check';(case/'constant/polyMesh').mkdir(parents=True,exist_ok=True)
    if not (case/'system/controlDict').exists():setup(case)
    check(shutil.disk_usage(P).free>(510000000 if (case/"constant/polyMesh/faces.gz").exists() else 975000000),'Space for temporary case insufficient')
    with ThreadPoolExecutor(5)as pool:
        futures=[pool.submit(write,k,v)for k,v in chunks(m,b)]
        report=paired(m)
        report.update(sha256=h,pairs=count,extraFaces=len(m['neighbour'])-count)
        (data/'after.json').write_text(json.dumps(report,indent=2))
        for f in futures:f.result()
    print('Validated full compressed case',flush=True)
if __name__=='__main__':main()
