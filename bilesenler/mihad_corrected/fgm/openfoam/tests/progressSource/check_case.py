"""Report saved internal fields and nonconservative projection magnitudes."""
import json
import re
import sys
from pathlib import Path
import numpy as np

def field(path):
    text=path.read_text(encoding='utf-8')
    m=re.search(r'internalField\s+nonuniform\s+List<scalar>\s+(\d+)\s*\((.*?)\)',text,re.S)
    if m:
        a=np.fromstring(m[2],sep=' ')
        assert len(a)==int(m[1]),path
        return a
    m=re.search(r'internalField\s+uniform\s+([^;]+);',text)
    return np.array([float(m[1])])

case=Path(sys.argv[1])
rows=[]
for p in sorted(case.iterdir(),key=lambda p:float(p.name) if p.name.replace('.','',1).isdigit() else -1):
    if not p.name.isdigit() or p.name=='0' or not (p/'FGM_CCorrection').exists():continue
    c=field(p/'C'); res=field(p/'FGM_CResidual');delta=field(p/'FGM_CCorrection')
    ys=sum(field(p/f'fgm_Y_{sp}') for sp in ('CO','CO2','H2O'))
    cn=field(p/'cNorm'); omega=field(p/'FGM_omegaCCurrent')
    rows.append({'step':int(p.name),'C_min':float(c.min()),'C_max':float(c.max()),
        'max_C_residual':float(np.max(np.abs(res))),
        'max_C_minus_species_sum':float(np.max(np.abs(c-ys))),
        'max_projection':float(np.max(np.abs(delta))),
        'upper_endpoint_positive_source':float(np.maximum(omega[cn>=1-1e-12],0).max(initial=0))})
    assert c.min()>=-1e-10 and c.max()<=1+1e-10
    assert np.max(np.abs(res))<2e-8
    assert np.max(np.abs(c-ys))<2e-7
assert rows,'No saved result fields'
log_path=case/'log.progress-fix'
if not log_path.exists():log_path=case/'log.simpleSprayFGMFOAM'
log=log_path.read_text(encoding='utf-8')
pattern=r'FGM progress projection: cells=(\d+), max \|delta C\|=([^,]+), signed rhoV deltaC \[kg\]=([^,]+), absolute rhoV deltaC \[kg\]=([^\s]+)'
projections=[list(map(float,m)) for m in re.findall(pattern,log)]
report={'saved_fields':rows,'projection_applications':len(projections),
 'max_projection_over_run':max(r[1] for r in projections),
 'sum_absolute_projection_kg_over_iterations':sum(r[3] for r in projections),
 'note':'Projection is nonconservative; iteration sums are not a physical flow rate.',
 'normal_exit':'\nEnd\n' in log}
(case/'progress-fix-report.json').write_text(json.dumps(report,indent=2),encoding='utf-8')
print(json.dumps(report,indent=2))
