"""Audit saved fields and unchanged strict-C checks for the stabilized test."""
from pathlib import Path
import json,re
import numpy as np
ROOT=Path(__file__).resolve().parents[3]
case=ROOT/'output/SydneyEtF6/axisymmetric2D-co-co2-stabilized'
times=sorted((d for d in case.iterdir() if d.is_dir() and d.name.isdigit() and int(d.name)>0),key=lambda d:int(d.name))
def scalar(path):
    text=path.read_text()
    m=re.search(r'internalField\s+nonuniform\s+List<scalar>\s+(\d+)\s*\((.*?)\)\s*;',text,re.S)
    if m:
        values=np.fromstring(m[2],sep=' ');assert len(values)==int(m[1])
    else:
        m=re.search(r'internalField\s+uniform\s+([^;]+);',text);assert m,path
        values=np.array([float(m[1])])
    assert np.isfinite(values).all(),path
    return values
states=[]
for folder in times:
    state={'iteration':int(folder.name)}
    for name in ('C','Zmean','Zvar','cNorm','FGM_CResidual','T','p','ha'):
        values=scalar(folder/name)
        state[name]={'min':float(values.min()),'max':float(values.max())}
    assert state['cNorm']['min']>=-1e-8 and state['cNorm']['max']<=1+1e-8
    assert state['T']['min']>0 and state['p']['min']>0
    states.append(state)
log=(case/'log.simpleSprayFGMFOAM').read_text()
execution=json.loads((case/'execution.json').read_text())
report={'case':str(case),'execution':execution,'states':states,
        'C_domain_error':'Physical C=' in log,'normal_end':bool(re.search(r'^End\s*$',log,re.M)),
        'clipping_or_tolerance_change':False,'convergence_or_experimental_validation':False,
        'changes':['PDF axes refined from 23x4 to 36x17; manifold chemistry unchanged',
                   'C and Zvar equation relaxation 0.1 instead of 0.5; other equations unchanged'],
        'interpolation_audit':json.loads((ROOT/'output/SydneyEtF6/pdf-marinov-co-co2-refined/interpolation_audit.json').read_text())}
report['passed_20_iterations']=bool(report['normal_end'] and execution.get('simpleSprayFGMFOAM',{}).get('returncode')==0 and states and states[-1]['iteration']==20 and not report['C_domain_error'])
(case/'strict_validation.json').write_text(json.dumps(report,indent=2))
print(json.dumps({k:v for k,v in report.items() if k!='states'},indent=2))
if states:print('Last state:',json.dumps(states[-1]))
