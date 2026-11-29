"""Verify an actual out-of-range C remains in a completed lookup-endpoint run."""
from pathlib import Path
import json,re
import numpy as np

ROOT=Path(__file__).resolve().parents[3]
case=ROOT/'output/SydneyEtF6/lookup-endpoint-smoke'
def scalar(path):
    text=path.read_text()
    m=re.search(r'internalField\s+nonuniform\s+List<scalar>\s+(\d+)\s*\((.*?)\)\s*;',text,re.S)
    if m:
        a=np.fromstring(m[2],sep=' ');assert len(a)==int(m[1])
    else:
        m=re.search(r'internalField\s+uniform\s+([^;]+);',text);assert m,path
        a=np.array([float(m[1])])
    assert np.isfinite(a).all(),path
    return a
states=[]
for step in (1,2):
    p=case/str(step)
    C,c,r,s=[scalar(p/n) for n in ('C','cNorm','FGM_CResidual','FGM_omegaCUsed')]
    upper=r>1e-10;lower=r< -1e-10
    assert np.all(c[upper]==1) and np.all(c[lower]==0)
    assert np.all(s[upper|lower]==0)
    assert np.all((c>=0)&(c<=1))
    examples=[{'cell':int(i),'C':float(C[i]),'lookup_c':float(c[i]),'C_residual':float(r[i]),'source':float(s[i])} for i in np.flatnonzero(upper|lower)[:5]]
    states.append({'iteration':step,'upper_count':int(upper.sum()),'lower_count':int(lower.sum()),'max_abs_C_residual':float(abs(r).max()),'examples':examples})
assert states[0]['upper_count']>0,'Regression case must exercise a real upper-bound exceedance'
log=(case/'log.simpleSprayFGMFOAM').read_text()
assert 'FGM physical C unchanged: lookup c=0 below Cu, c=1 above Cb' in log
assert re.search(r'^End\s*$',log,re.M) and 'FOAM FATAL' not in log
report={'passed':True,'states':states,'physical_C_not_projected':True,'normal_end':True,'convergence_or_experimental_validation':False}
(case/'endpoint_validation.json').write_text(json.dumps(report,indent=2))
print(json.dumps(report,indent=2))
