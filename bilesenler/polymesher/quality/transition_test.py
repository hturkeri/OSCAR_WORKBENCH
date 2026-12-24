"""Close cut faces of the existing local sample and run the compiled kernels."""
from pathlib import Path
import numpy as np
import subprocess, tempfile

here=Path(__file__).resolve().parent
with np.load(here.parent/'review20/work/sub.npz',allow_pickle=False) as z:
    p,level,o,n,a,v=(z[k] for k in ('p','lv','o','n','a','v'))
n=np.pad(n,(0,len(o)-len(n)),constant_values=-1)
assert np.all((o>=0)|(n>=0))
inside=(o>=0)&(n>=0)
indices=np.r_[np.flatnonzero(inside),np.flatnonzero(~inside)]
length=np.diff(a)[indices]
off=np.r_[0,length.cumsum()].astype('i4')
owner=np.where(o<0,n,o)[indices]
neigh=n[inside]
idx=np.arange(len(v))-np.repeat(off[:-1],length)
# A retained neighbour sees the reversed original loop as its outward boundary.
idx=np.where(np.repeat(o[indices]<0,length),
             np.repeat(a[indices+1],length)-1-idx,np.repeat(a[indices],length)+idx)
with tempfile.TemporaryDirectory() as folder:
    path=Path(folder)/'sample.bin'
    with path.open('wb') as out:
        np.array([len(p),len(level),len(o),len(neigh),len(v)],dtype='<i4').tofile(out)
        p.astype('<f8').tofile(out)
        for data in (level,owner,neigh,off,v[idx]):
            data.astype('<i4').tofile(out)
    subprocess.run([str(here/'build/transition_test.exe'),str(path)],check=True,timeout=600)
