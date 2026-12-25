"""Sparse deep-layer traversal. Refuse a partial mapping rather than moving orphan layer nodes."""
from pathlib import Path
import ctypes as ct,numpy as np

def trace(m,depth,wall,seeds):
    a,v,o,n=(m[k] for k in ('offsets','conn','owner','neighbour'))
    if not all(x.dtype==np.int32 and x.flags.c_contiguous for x in (a,v,o,n)):raise ValueError('Expected int32 addressing')
    if not len(seeds) or len(seeds)*(depth+1)>len(m['points']):return np.empty((0,depth+1),np.int32)
    if len(wall)!=len(o) or wall.dtype!=np.bool_ or not wall.flags.c_contiguous:raise ValueError('Unexpected wall mask')
    if len(n)>len(o) or len(a)!=len(o)+1 or a[0]!=0 or a[-1]!=len(v) or not np.all(a[:-1]<=a[1:]):raise ValueError('Inconsistent offsets')
    stack=np.empty((len(seeds),depth+1),np.int32)
    nc=int(max(o.max(),n.max(initial=-1)))+1
    if nc>len(o) or nc<1 or max(len(v),len(m['points']))>2147483647:raise ValueError('Unsupported mesh size')
    f=ct.CDLL(str(Path(__file__).with_name('trace.dll'))).trace
    f.argtypes=[ct.c_int]*6+[ct.c_void_p]*6
    status=f(len(m['points']),nc,len(o),len(n),depth,len(seeds),*(x.ctypes.data for x in (a,v,o,n,wall,stack)))
    if status<0:raise RuntimeError('Layer traversal failed')
    if status==0:return np.empty((0,depth+1),np.int32)
    if not np.array_equal(stack[:,0],seeds):raise ValueError('Unexpected wall indices')
    return stack
