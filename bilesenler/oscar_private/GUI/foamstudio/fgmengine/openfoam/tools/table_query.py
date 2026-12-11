"""Independent SciPy reference for C++ table queries and boundary preparation."""
import numpy as np
from scipy.interpolate import RegularGridInterpolator


class Table:
    def __init__(self,path):
        with np.load(path) as a:
            self.axes=[a[k].copy() for k in ('Zmean','Zseg','c','eta')]
            self.names=list(map(str,a['columns']));self.values=a['values'].copy()
        self.interp=RegularGridInterpolator(self.axes,self.values,bounds_error=False,fill_value=None)

    def at(self,z,g,c,eta):
        point=np.array([z,g,c,eta],dtype=float)
        if not np.isfinite(point).all():raise ValueError('Nonfinite table query')
        for i,(x,axis) in enumerate(zip(point,self.axes)):
            tolerance=1e-8 if i==2 else 0.
            if x<axis[0]-tolerance or x>axis[-1]+tolerance:
                raise ValueError('Table coordinate outside represented range; no C clipping')
        return self.interp(point[None,:])[0]

    def progress_coordinate(self,z,g,C):
        base=self.at(z,g,0,0);u,b=[base[self.names.index(n)] for n in ('C_u','C_b')]
        if not np.isfinite(C):raise ValueError('Nonfinite physical C')
        if C<u:return 0.
        if C>b:return 1.
        return float((C-u)/(b-u)) if b>u else 0.

    def query(self,z,var,C,h):
        zz=float(np.clip(z,0,1));vm=zz*(1-zz)
        g=float(np.clip(var/vm,0,1)) if vm>1e-14 else 0.
        c=self.progress_coordinate(zz,g,C)
        base=self.at(zz,g,c,0)
        mn,ad,mx=[base[self.names.index(k)] for k in ('h_min_J_kg','h_ad_J_kg','h_max_J_kg')]
        span=ad-mn if h<ad else mx-ad
        eta=float(np.clip((h-ad)/span,-1,1)) if span>1e-6 else 0.
        return (zz,g,c,eta),self.at(zz,g,c,eta)
