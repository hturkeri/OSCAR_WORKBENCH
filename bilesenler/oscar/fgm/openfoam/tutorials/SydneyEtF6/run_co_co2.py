"""Prepare a fresh CO+CO2 Sydney case, audit its table, then test the solver."""
from pathlib import Path
import hashlib,json,re,subprocess,sys,argparse
import numpy as np
HERE=Path(__file__).resolve().parent;ROOT=HERE.parents[2]
sys.path.insert(0,str(ROOT));sys.path.insert(0,str(HERE))
from prepare import prepare
from windows_runtime import NativeRuntime
base=ROOT/'output/SydneyEtF6'
p=argparse.ArgumentParser();p.add_argument('--tag',default='marinov-co-co2');p.add_argument('--case-name',default='axisymmetric2D-co-co2');p.add_argument('--scalar-relax',type=float);p.add_argument('--prepared',action='store_true');args=p.parse_args()
pdf=base/('pdf-'+args.tag);case=base/args.case_name
summary=json.loads((case/'case_summary.json').read_text()) if args.prepared else prepare(case,pdf)
meta=json.loads((case/'constant/tableMetadata.json').read_text())
assert meta['source_metadata']['config']['progress']=='CO:1,CO2:1'
assert meta['source_endpoint_policy']=='zero-at-c0-c1'
assert meta['source_enthalpy_policy']=='adiabatic-volumetric-frozen'
audit={'flame_attempts':meta['source_metadata']['flame_attempts']}
with np.load(case/'constant/table.npz') as a:
    names=list(a['columns']);v=a['values'];ei=int(np.flatnonzero(a['eta']==0)[0])
    field=lambda name:v[...,names.index(name)]
    error=float(np.max(abs(field('C')-field('Y_CO')-field('Y_CO2'))))
    assert error<1e-12,error
    audit['max_C_minus_YCO_YCO2']=error
    for name in ('omega_C_kg_m3_s','omega_c_kg_m3_s'):
        values=field(name)
        assert np.max(abs(values[..., [0,-1],:]))==0
        assert np.max(abs(values-values[...,ei:ei+1]))==0
    audit['zero_endpoints_and_eta_invariance']=True
    audit['pilot_C']=summary['states']['pilot']['C']
    assert audit['pilot_C']>0
rt=NativeRuntime();dll=rt.root/'bin/libFGMTable.dll';blob=dll.read_bytes()
audit['progress_lookup_policy']='C unchanged; c=0 below Cu, c=1 above Cb'
if args.scalar_relax is not None:
    assert 0<args.scalar_relax<=1
    for field in ('C','Zvar'):
        rt.dictionary(case,'system/fvSolution','relaxationFactors/equations/'+field,args.scalar_relax)
    audit['C_Zvar_equation_relaxation']=args.scalar_relax
audit['FGMTable_dll_sha256']=hashlib.sha256(blob).hexdigest()
(case/'table_audit.json').write_text(json.dumps(audit,indent=2))
with (case/'log.runner').open('w') as log:
    r=subprocess.run([sys.executable,str(HERE/'run.py'),'--case',str(case),'--solve','--iterations','20'],cwd=ROOT,stdout=log,stderr=subprocess.STDOUT)
text=(case/'log.simpleSprayFGMFOAM').read_text(errors='replace')
report={'case':str(case),'progress':'C=Y_CO+Y_CO2','table_audit':audit,
        'requested_iterations':20,'runner_returncode':r.returncode,
        'execution':json.loads((case/'execution.json').read_text()),
        'last_started_iteration':re.findall(r'^Time = (.*)$',text,re.M)[-1:],
        'normal_end':bool(re.search(r'^End\s*$',text,re.M))}
m=re.search(r'Physical C=([^\s]+) outside represented \[Cu,Cb\]=\[([^,]+),([^\]]+)\] at Z=([^,]+), g=([^\s]+)',text)
report['C_domain_error']=bool(m)
if m:
    C,u,b,z,g=[float(x.rstrip('.')) for x in m.groups()]
    report['failure']={'C':C,'Cu':u,'Cb':b,'Z':z,'g':g,'normalized_c':(C-u)/(b-u),'upper_excess_percent':100*(C-b)/(b-u)}
report['log_tail']=text[-3500:]
(case/'rerun_report.json').write_text(json.dumps(report,indent=2))
(case/'README.txt').write_text('Sydney EtF6 / Experiment B\nC = Y_CO + Y_CO2 (mass fractions).\n'
    'S_C is zero at c=0,1 and fixed at its adiabatic value in interior c nodes across eta.\n'
    'Fresh 2D axisymmetric case; pilot C and carrier weights regenerated from the new table.\n'
    'Physical C stays unchanged; table lookup uses c=0 below Cu and c=1 above Cb. See rerun_report.json for test status.\n'
    'No convergence or experimental validation claim.\n')
print(json.dumps(report,indent=2))
