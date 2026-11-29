"""Isolated strict-C rerun using the currently bound Sydney table."""
from pathlib import Path
import datetime,hashlib,json,re,shutil,subprocess,sys
import numpy as np
ROOT=Path(__file__).resolve().parents[3];sys.path.insert(0,str(ROOT))
from windows_runtime import NativeRuntime
base=ROOT/'output/SydneyEtF6';source=base/'axisymmetric2D'
case=base/('strict-zero-endpoints-'+datetime.datetime.now().strftime('%Y%m%d-%H%M%S'))
case.mkdir()
for name in ('0','constant','system'):
    shutil.copytree(source/name,case/name)
for name in ('case_summary.json','README.txt','fixed_source_report.json'):
    shutil.copy2(source/name,case/name)
(case/'SydneyEtF6.foam').touch()
meta=json.loads((case/'constant/tableMetadata.json').read_text())
assert meta['source_endpoint_policy']=='zero-at-c0-c1'
assert meta['source_enthalpy_policy']=='adiabatic-volumetric-frozen'
with np.load(case/'constant/table.npz') as data:
    for name in ('omega_C_kg_m3_s','omega_c_kg_m3_s'):
        values=data['values'][...,list(data['columns']).index(name)]
        assert np.max(abs(values[..., [0,-1],:]))==0
runtime=NativeRuntime();dll=runtime.root/'bin/libFGMTable.dll'
blob=dll.read_bytes();assert b'No C field or source clipping was applied' in blob,'Strict-C runtime not found'
digest=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
report={'case':str(case),'requested_iterations':20,'table_sha256':digest(case/'constant/fgmTable'),
        'source_table_sha256':digest(source/'constant/fgmTable'),'FGMTable_dll_sha256':digest(dll),
        'endpoint_policy':meta['source_endpoint_policy'],'strict_C_binary_message_present':True}
(base/'latest_strict_zero_run.json').write_text(json.dumps(report,indent=2))
print('CASE: '+str(case),flush=True)
with (case/'log.runner').open('w') as log:
    result=subprocess.run([sys.executable,str(Path(__file__).with_name('run.py')),'--case',str(case),'--solve','--iterations','20'],cwd=ROOT,stdout=log,stderr=subprocess.STDOUT)
logfile=case/'log.simpleSprayFGMFOAM'
text=logfile.read_text(errors='replace') if logfile.exists() else ''
error=re.search(r'Physical C=([^\s]+) outside represented \[Cu,Cb\]=\[([^,]+),([^\]]+)\] at Z=([^,]+), g=([^\s]+)',text)
report.update(runner_returncode=result.returncode,execution=json.loads((case/'execution.json').read_text()) if (case/'execution.json').exists() else {},
    last_started_iteration=re.findall(r'^Time = (.*)$',text,re.M)[-1:] or None,
    strict_raw_source_log='FGM physical C: unmodified table source; no C clipping' in text,
    C_domain_error=bool(error),normal_end=bool(re.search(r'^End\s*$',text,re.M)))
if error:
    C,u,b,z,g=[float(value.rstrip('.')) for value in error.groups()]
    report['failure']={'C':C,'Cu':u,'Cb':b,'Z':z,'g':g,'normalized_c':(C-u)/(b-u),'relative_upper_excess_percent':100*(C-b)/(b-u)}
report['log_tail']=text[-4500:]
(case/'rerun_report.json').write_text(json.dumps(report,indent=2))
(base/'latest_strict_zero_run.json').write_text(json.dumps(report,indent=2))
print(json.dumps(report,indent=2),flush=True)
