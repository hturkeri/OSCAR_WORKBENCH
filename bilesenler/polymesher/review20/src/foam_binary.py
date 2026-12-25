"""Reader for the engine's LSB/32/64 compact, uncompressed test outputs only."""
from pathlib import Path
import numpy as np, re

def read_binary_polymesh(case,mapped=False):
    d=Path(case)
    if (d/'constant/polyMesh').is_dir():d=d/'constant/polyMesh'
    def arrays(name,types):
        with (d/name).open('rb') as fp:
            header=fp.read(4096)
            end=header.index(b'}')+1
            if b'LSB;label=32;scalar=64' not in header[:end]:raise ValueError('Unsupported arch')
            fp.seek(end)
            for dtype,w in types:
                pos=fp.tell()
                m=re.match(rb'\s*(\d+)\s*\(',fp.read(96))
                if not m:raise ValueError('Expected compact list '+name)
                fp.seek(pos+m.end())
                count=int(m[1])*w
                if count*np.dtype(dtype).itemsize>(d/name).stat().st_size:raise ValueError('Bad count')
                if mapped and count:
                    pos=fp.tell()
                    x=np.memmap(fp,dtype=dtype,mode='r',offset=pos,shape=(count,))
                    fp.seek(pos+x.nbytes)
                else:x=np.fromfile(fp,dtype=dtype,count=count)
                if len(x)!=count or fp.read(1)!=b')':raise ValueError('Incomplete '+name)
                yield x
    a,v=arrays('faces',[('<i4',1)]*2)
    p,=arrays('points',[('<f8',3)])
    o,=arrays('owner',[('<i4',1)])
    n,=arrays('neighbour',[('<i4',1)])
    if (len(a)!=len(o)+1 or not len(o) or a[0]!=0 or a[-1]!=len(v)
        or np.any(np.diff(a)<3) or len(n)>len(o) or v.min()<0 or v.max()>=len(p)//3
        or o.min()<0 or np.any(o[:len(n)]>=n) or max(o.max(),n.max(initial=-1))>=len(o)
        or not np.isfinite(p).all()): raise ValueError('Bad connectivity or coordinates')
    patches=[]
    end=len(n)
    raw=(d/'boundary').read_text().split('}',1)[1]
    for name,body in re.findall(r'([^\s{}()]+)\s*\{([^{}]*)\}',raw):
        fields=dict(re.findall(r'(type|nFaces|startFace)\s+([^;\s]+)\s*;',body))
        size=int(fields['nFaces'])
        if int(fields['startFace'])!=end or size<0:raise ValueError('Patch gap')
        patches.append(dict(name=name,type=fields['type'],nFaces=size,startFace=end))
        end+=size
    if end!=len(o):raise ValueError('Missing patches')
    return dict(points=p.reshape(-1,3),owner=o,neighbour=n,offsets=a,conn=v,patches=patches)
