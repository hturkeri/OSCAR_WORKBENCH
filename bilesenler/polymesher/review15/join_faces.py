"""Merge only coplanar boundary polygons sharing one edge, owner and patch."""
from collections import defaultdict
import numpy as np
import re

def union(x,y,p):
    common=set(x)&set(y)
    if len(common)!=2:return
    a,b=common
    if x[(x.index(a)+1)%len(x)]!=b:a,b=b,a
    if x[(x.index(a)+1)%len(x)]!=b or y[(y.index(b)+1)%len(y)]!=a:return
    def chain(t,i):
        k=t.index(i)
        return (t[k:]+t[:k])[:-1]
    z=chain(x,b)+chain(y,a)
    q=p[z]-p[a]
    normal=np.cross(p[b]-p[a],q)
    mag=np.linalg.norm(normal,axis=1)
    if not mag.max():return
    n=normal[mag.argmax()]/mag.max()
    if np.abs(q@n).max()>1.e-10*np.linalg.norm(q,axis=1).max():return
    # Polygons must lie on opposite sides of the common edge.
    sides=normal@n
    if sides[1:len(x)-1].min()*sides[len(x):].max()>=0 and sides[1:len(x)-1].max()*sides[len(x):].min()>=0:return
    if (sides[1:len(x)-1].min()<0<sides[1:len(x)-1].max() or sides[len(x):].min()<0<sides[len(x):].max()):return
    return z

def merge(mesh,d):
    p,a,v,o,n=[mesh[k] for k in ('points','offsets','conn','owner','neighbour')]
    ni=len(n)
    if (d/'faceZones').exists() or any(x['type'] not in ('patch','wall') for x in mesh['patches']):return 0
    cuts={}
    counts=[]
    for patch in mesh['patches']:
        groups=defaultdict(list)
        start=patch['startFace']
        for i in range(start,start+patch['nFaces']):groups[o[i]].append(i)
        count=patch['nFaces']
        for group in groups.values():
            if len(group)<2:continue
            for i in group:
                if i in cuts:continue
                t=list(v[a[i]:a[i+1]])
                for j in group:
                    if j<=i or j in cuts:continue
                    r=union(t,list(v[a[j]:a[j+1]]),p)
                    if r is not None:
                        cuts[i]=t=r
                        cuts[j]=[]
                        count-=1
        counts.append(count)
    if not cuts:return 0
    lengths=np.diff(a)
    mask=np.ones(len(o),dtype=bool)
    tail=[]
    for i in range(ni,len(o)):
        z=cuts.get(i,v[a[i]:a[i+1]])
        if len(z)==0:mask[i]=False
        else:tail.extend(z);lengths[i]=len(z)
    A=np.empty(mask.sum()+1,dtype=np.int32)
    A[0]=0
    np.cumsum(lengths[mask],out=A[1:])
    V=np.concatenate((v[:a[ni]],np.array(tail,dtype=np.int32)))
    O=o[mask]
    def write(key,*arrays):
        file=d/key
        raw=file.read_bytes()
        head=raw[:raw.index(b'}')+1]
        head=re.sub(rb'nFaces:\d+',b'nFaces:'+str(len(O)).encode(),head)
        with file.open('wb') as stream:
            stream.write(head+b'\n')
            for arr in arrays:
                stream.write(('\n%d\n('%len(arr)).encode())
                arr.tofile(stream)
                stream.write(b')\n')
    write('faces',A,V)
    write('owner',O)
    write('neighbour',n)
    file=d/'boundary'
    data=file.read_bytes()
    nums=iter(counts)
    data=re.sub(rb'nFaces\s+\d+;',lambda _:b'nFaces '+str(next(nums)).encode()+b';',data)
    starts=iter(np.cumsum([ni]+counts))
    data=re.sub(rb'startFace\s+\d+;',lambda _:b'startFace '+str(next(starts)).encode()+b';',data)
    file.write_bytes(data)
    return len(o)-len(O)
