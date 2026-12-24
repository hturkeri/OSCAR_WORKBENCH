"""Regenerate stage 19 from the exact stage 18 reference.
Usage: python replay19.py stage18Root [newOutputFolder]. No output argument verifies in memory.
"""
from pathlib import Path
import sys,hashlib,tempfile,shutil,json,re
import numpy as np
from patch import apply
from rebuild import rebuild,check
from foam_binary import read_binary_polymesh
from pm_gate import digest
from flow import setup
data=Path(__file__).resolve().parents[1]/'19'
def chunks(m,raw):
    for name,kind,keys in [('points','vectorField',['points']),('faces','faceCompactList',['offsets','conn']),('owner','labelList',['owner']),('neighbour','labelList',['neighbour'])]:
        header=('FoamFile\n{\n    version 2.0;\n    format binary;\n    arch "LSB;label=32;scalar=64";\n    class '+kind+';\n    location "constant/polyMesh";\n    object '+name+';\n}\n\n').encode()
        pieces=[header]
        for key in keys:
            a=m[key];pieces.extend([f'{len(a)}('.encode(),memoryview(a).cast('B'),b')\n'])
        yield name,pieces
    patches=iter(m['patches'])
    body,n=re.subn(rb'(\bstartFace\s+)\d+',lambda hit:hit[1]+str(next(patches)['startFace']).encode(),raw)
    check(n==len(m['patches']),'Invalid patches')
    yield 'boundary',[body]
def run(root,dest=None):
    check(sys.byteorder=='little','Requires a little-endian platform')
    check(dest is None or not dest.exists(),'Select a new output directory')
    src=root/'diagnostic/constant/polyMesh'
    ref=json.loads((data/'change.json').read_text())
    result=json.loads((data/'after.json').read_text())
    check(digest(src)==ref['source'],'Not the original 18 mesh')
    check(hashlib.sha256((root/'levels.npy').read_bytes()).hexdigest()=='fc4c776f5385c043cdb1a4bdbb36862d2d06dff5affdb35d836b4350ac484fe9','Incorrect levels')
    m=read_binary_polymesh(src,mapped=True)
    with np.load(data/'repair.npz',allow_pickle=False) as z:
        mid,keep,f,L=apply(m,z['a'],z['b'],z['z'])
        del m
        final,h=rebuild(mid,z['ed'],z['q'])
        del mid
        idx=z['ids'];xyz=z['xyz']
        check(idx[0]>=0 and idx[-1]<len(final['points']) and (np.diff(idx)>0).all() and np.isfinite(xyz).all(),'Invalid coordinates')
        final['points'][idx]=xyz
    if dest:dest.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(dir=dest.parent if dest else None)as staging:
        case=Path(staging)/'19';poly=case/'diagnostic/constant/polyMesh'
        if dest:poly.mkdir(parents=True)
        raw=(src/'boundary').read_bytes()
        hs=hashlib.sha256()
        for name,parts in chunks(final,raw):
            hs.update((name+':'+str(sum(map(len,parts)))+':').encode())
            for item in parts:hs.update(item)
            if dest:
                with (poly/name).open('xb')as stream:
                    for item in parts:stream.write(item)
        check(hs.hexdigest()==result['sha256'],'Output sha256 mismatch')
        if dest:
            check(digest(poly)==result['sha256'],'File hash mismatch')
            shutil.copyfile(root/'levels.npy',case/'levels.npy')
            for name in ('change.json','after.json'):shutil.copyfile(data/name,case/name)
            setup(case/'diagnostic')
            case.rename(dest)
        print('Replay OK',hs.hexdigest())
if __name__=='__main__':run(*map(Path,sys.argv[1:]))

