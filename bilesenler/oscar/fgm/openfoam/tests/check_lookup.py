"""Generate/check C++ lookup regression against independent SciPy interpolation."""
from pathlib import Path
import argparse
import sys
import numpy as np
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tools'))
from table_query import Table

def main(table_path,work,check):
    work=Path(work);work.mkdir(parents=True,exist_ok=True);table=Table(table_path)
    if not check:
        rng=np.random.default_rng(49213);queries=[]
        nodes=[(z,g,c,e) for z in (0,.042726023454730824,.15637226482558783,1)
               for g in (0,1) for c in (0,.37,1) for e in (-1,0,1)]
        nodes += [tuple([*rng.random(3),rng.uniform(-1,1)]) for _ in range(100)]
        for z,g,c,e in nodes:
            data=table.at(z,g,c,e)
            queries.append([z,g*z*(1-z),data[table.names.index('C')],data[table.names.index('h_J_kg')]])
        queries.extend([[-.01,-.1,0,-1e9],[1.01,1,1,1e9]])
        np.savetxt(work/'queries.txt',queries,fmt='%.17g')
    else:
        expected=[]
        for z,v,C,h in np.loadtxt(work/'queries.txt'):
            coords,values=table.query(z,v,C,h);expected.append([*coords,*values])
        actual=np.loadtxt(work/'actual.txt');expected=np.array(expected)
        np.testing.assert_allclose(actual,expected,rtol=2e-8,atol=2e-6)
        print(f'{len(expected)} C++ queries: all coordinates and {len(table.names)} fields match SciPy')

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('table');p.add_argument('work');p.add_argument('--check',action='store_true')
    a=p.parse_args();main(a.table,a.work,a.check)
