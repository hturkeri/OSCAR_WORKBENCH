"""Join adjacent pieces of the internal face shared by a pair of layer cells."""
import numpy as np
import re

def outline(x,y):
    common=set(x)&set(y)
    if len(common)!=2:return
    a,b=common
    if x[(x.index(a)+1)%len(x)]!=b:a,b=b,a
    if x[(x.index(a)+1)%len(x)]!=b or y[(y.index(b)+1)%len(y)]!=a:return
    def chain(t,i):
        k=t.index(i)
        return (t[k:]+t[:k])[:-1]
    z=chain(x,b)+chain(y,a)
    if len(set(z))==len(z):return z

def output(d,a,v,o,n,counts):
    def write(key,*arrays):
        file=d/key
        with file.open('rb') as stream: raw=stream.read(4096)
        head=raw[:raw.index(b'}')+1]
        head=re.sub(rb'nFaces:\d+',b'nFaces:'+str(len(o)).encode(),head)
        head=re.sub(rb'nInternalFaces:\d+',b'nInternalFaces:'+str(len(n)).encode(),head)
        head=re.sub(rb'nCells:\d+',b'nCells:'+str(1+int(max(o.max(),n.max(initial=-1)))).encode(),head)
        with file.open('wb') as stream:
            stream.write(head+b'\n')
            for arr in arrays:
                stream.write(('\n%d\n('%len(arr)).encode())
                np.asarray(arr,dtype='<i4').tofile(stream)
                stream.write(b')\n')
    write('faces',a,v)
    write('owner',o)
    write('neighbour',n)
    file=d/'boundary'
    data=file.read_bytes()
    nums=iter(counts)
    data=re.sub(rb'nFaces\s+\d+;',lambda _:b'nFaces '+str(next(nums)).encode()+b';',data)
    starts=iter(np.cumsum([len(n)]+counts))
    data=re.sub(rb'startFace\s+\d+;',lambda _:b'startFace '+str(next(starts)).encode()+b';',data)
    file.write_bytes(data)

def consolidate(m,d):
    o,n,a,v,p=[m[k] for k in ('owner','neighbour','offsets','conn','points')]
    l=len(n)
    dup=np.flatnonzero((o[1:l]==o[:l-1])&(n[1:]==n[:-1]))
    if not len(dup):return 0

    h=np.diff(a)
    keep=np.ones(len(o),bool)
    good=np.ones(len(v),bool)
    # Join the full disk only. Interior vertices or multiple boundary loops are rejected.
    for group in np.split(dup,np.flatnonzero(np.diff(dup)>1)+1):
        i=int(group[0]);end=int(group[-1])+2
        edges=set()
        verts=set()
        for j in range(i,end):
            ring=list(v[a[j]:a[j+1]])
            verts.update(ring)
            for x,y in zip(ring,ring[1:]+ring[:1]):
                if (y,x) in edges:edges.remove((y,x))
                else:edges.add((x,y))
        if len(edges)!=len(verts) or len(verts)>32:continue
        nxt=dict(edges)
        if len(nxt)!=len(edges):continue
        start=int(v[a[i]])
        z=[start]
        while len(z)<len(verts) and z[-1] in nxt:z.append(nxt[z[-1]])
        if set(z)!=verts or nxt.get(z[-1])!=start:continue
        v[a[i]:a[i]+len(z)]=z
        good[a[i]+len(z):a[end]]=False
        keep[i+1:end]=False
        h[i]=len(z)
    removed=int((~keep).sum())
    if not removed:return 0
    A=np.r_[np.int32(0),np.cumsum(h[keep],dtype=np.int32)]
    output(d,A,v[good],o[keep],n[keep[:l]],[x['nFaces'] for x in m['patches']])
    return removed
