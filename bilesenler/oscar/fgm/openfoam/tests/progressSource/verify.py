"""Endpoint-zero source and unclipped physical-C regression."""
import json
import sys
from pathlib import Path
import numpy as np

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / 'openfoam/tools'))
from table_query import Table

WORK = ROOT / 'output/endpoint-zero-test'
TABLE = ROOT / 'output/NISTmethanolSpray/reacting-coarse-wsl-Cfix/constant/table.npz'

def prepare():
    WORK.mkdir(exist_ok=True)
    tab = Table(TABLE)
    rng = np.random.default_rng(412)
    rows, expected = [], []
    first, last = tab.axes[2][1], tab.axes[2][-2]
    idx = {n: tab.names.index(n) for n in ('C_u', 'C_b', 'h_J_kg', 'omega_C_kg_m3_s')}
    for _ in range(100):
        z, g, eta = rng.uniform(.005,.95), rng.uniform(0,.95), rng.uniform(-1,1)
        for c in (0., 1e-8, first*.5, first, .4, last, (1+last)/2, 1-1e-8, 1.):
            a = tab.at(z,g,c,eta)
            u,b = a[idx['C_u']],a[idx['C_b']]
            C = u+c*(b-u)
            h = a[idx['h_J_kg']]
            # Recover coordinates exactly as a runtime caller does, independently.
            q, val = tab.query(z,g*z*(1-z),C,h)
            zz,gg,cc,ee=q
            raw = val[idx['omega_C_kg_m3_s']]
            s=0. if cc<=1e-12 or cc>=1-1e-12 else raw
            for dt in (1e-6,1.,1e6):
                rows.append((z,g*z*(1-z),C,h,dt,1.))
                expected.append((raw,s,u,b,cc))
    np.savetxt(WORK/'input.txt', rows)
    np.save(WORK/'expected.npy',expected)

def verify():
    actual=np.loadtxt(WORK/'output.txt')
    expected=np.load(WORK/'expected.npy')
    np.testing.assert_allclose(actual[:,:2],expected[:,:2],atol=2e-8,rtol=2e-7)
    np.testing.assert_allclose(actual[:,3:5],expected[:,2:4],atol=2e-10,rtol=2e-8)
    inputs=np.loadtxt(WORK/'input.txt')
    np.testing.assert_allclose(actual[:,2],inputs[:,2]+inputs[:,4]*actual[:,1]/inputs[:,5],rtol=2e-12,atol=1e-8)
    upper=expected[:,4]>1-1e-12
    endpoint=(expected[:,4]<=1e-12)|(expected[:,4]>=1-1e-12)
    assert np.all(actual[endpoint,1]==0)
    np.testing.assert_allclose(actual[~endpoint,1],actual[~endpoint,0],rtol=0,atol=0)
    assert np.any(actual[upper,0]>1e-5), 'Fixture must exercise nonzero raw endpoint source'
    report={'queries':len(actual),'reference_source_match':True,
            'endpoint_source_zero':True,'interior_source_unchanged':True,'field_clipping':False,
            'endpoint_queries':int(endpoint.sum()),
            'max_raw_upper_source':float(actual[upper,0].max())}
    (WORK/'report.json').write_text(json.dumps(report,indent=2),encoding='utf-8')
    print(json.dumps(report,indent=2))

if __name__=='__main__':
    (prepare if sys.argv[1]=='prepare' else verify)()
