import ctypes as ct
import numpy as np
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parent))
from columns import output

def remesh(m,stack,d,ref=None):
    lib=ct.CDLL(str(Path(__file__).with_name('patch.dll')))
    fun=lib.remesh
    I,P=ct.c_int,ct.c_void_p
    fun.argtypes=[I]*4+[P]*5+[I,P,I,P,I,P,I,I,P]
    p=m['points']
    n=len(m['neighbour']);nf=len(m['owner']);nc=int(max(m['owner'].max(),m['neighbour'].max(initial=-1)))+1
    def extra(k,count):
        x=m[k];b=np.empty(len(x)+count,dtype=np.int32);b[:len(x)]=x
        return b
    # Native output tests total faces, including boundary faces, against maxf.
    # Allocate both address buffers with matching total capacity.
    reserve=max(40000,nf//32)
    a=extra('offsets',reserve)
    v=extra('conn',max(200000,6*reserve))
    o=extra('owner',reserve)
    nei=extra('neighbour',nf-n+reserve)
    info=np.zeros(10,dtype=np.int32)
    counts=np.array([b['nFaces'] for b in m['patches']],np.int32)
    if not len(counts):raise ValueError("No patches")
    status=fun(len(p),nf,n,nc,*(x.ctypes.data for x in (p,a,v,o,nei)),stack.shape[1]-1,
        stack.ctypes.data,len(stack),counts.ctypes.data,len(counts),info.ctypes.data,min(len(o),len(nei)),len(v),ref.ctypes.data if ref is not None else None)
    if status:raise RuntimeError(f"Topology error {status}")
    num,faces,ni,nv,cut=map(int,info[:5])
    output(d,a[:faces+1],v[:nv],o[:faces],nei[:ni],counts.tolist())
    return dict(cells=num,faces=faces,internal=ni,splitColumns=cut,collapsed=int(info[5]),splitCore=int(info[6]))
