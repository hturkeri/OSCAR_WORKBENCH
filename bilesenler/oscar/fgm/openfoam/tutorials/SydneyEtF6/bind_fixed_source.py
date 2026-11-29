"""Validate and replace only table/carrier artifacts; preserve mesh, BCs and results."""
from pathlib import Path
import sys,json,shutil,datetime,argparse
import numpy as np
ROOT=Path(__file__).resolve().parents[3];sys.path.insert(0,str(ROOT))
from openfoam.tools.prepare_table import prepare
from openfoam.tools.prepare_spray_thermo import prepare as carrier
from openfoam_case import validate_table,CaseOptions
base=ROOT/'output/SydneyEtF6';case=base/'axisymmetric2D'
p=argparse.ArgumentParser();p.add_argument('--tag',default='marinov-fixed-source');args=p.parse_args()
source=base/('pdf-'+args.tag);stage=base/('export-'+args.tag)
metadata=json.loads((source/'metadata.json').read_text())
endpoint_policy=metadata.get('source_endpoint_policy','raw')
checks={}
for kind,path in [('manifold',base/('manifold-'+args.tag)/'manifold.npz'),('pdf',source/'table.npz')]:
    with np.load(path) as a:
        names=list(a['columns']);v=a['values'];ei=int(np.flatnonzero(a['eta']==0)[0])
        checks[kind]={}
        for name in ['omega_C_kg_m3_s','omega_c_kg_m3_s']:
            values=v[...,names.index(name)]
            delta=float(np.max(abs(values-values[...,ei:ei+1])))
            assert delta==0,(kind,name,delta)
            checks[kind][name+'_max_eta_difference']=delta
            if endpoint_policy=='zero-at-c0-c1':
                endpoint_max=float(np.max(abs(values[..., [0,-1],:])))
                assert endpoint_max==0,(kind,name,endpoint_max)
                checks[kind][name+'_max_endpoint_abs']=endpoint_max
        assert np.isfinite(v).all()
        species=v[...,[i for i,n in enumerate(names) if str(n).startswith('Y_')]]
        assert np.max(abs(species.sum(-1)-1))<1e-8
checks['validation']=validate_table(source,CaseOptions(solver='simpleSprayFGMFOAM',liquid='C2H5OH'))
prepare(source,stage);carrier(stage,liquid_name='C2H5OH')
checks['carrier_conservation']=json.loads((stage/'fgmCarrierThermo.json').read_text())['conservation']
backup=case/'fgm-backups'/('before-fixed-source-'+datetime.datetime.now().strftime('%Y%m%d-%H%M%S'))
backup.mkdir(parents=True)
for name in ['fgmTable','table.npz','tableMetadata.json','fgmCarrierThermo','fgmCarrierThermo.json']:
    target=case/'constant'/name
    if target.exists():shutil.copy2(target,backup/name)
    shutil.copy2(stage/name,target)
checks.update(source=str(source),backup=str(backup),policy='adiabatic-volumetric-frozen',
              endpoint_policy=endpoint_policy,
              CFD_rerun=False,note='Existing 20-iteration results use the previous table/runtime; not validation of this updated table. Strict C-domain checks unchanged; source endpoints follow the documented table policy.')
(case/'fixed_source_report.json').write_text(json.dumps(checks,indent=2))
summary=json.loads((case/'case_summary.json').read_text())
summary['source_enthalpy_policy']='adiabatic-volumetric-frozen'
summary['source_endpoint_policy']=endpoint_policy
summary['table_source']=str(source)
summary['current_table_CFD_run']='NOT RUN; existing results predate this table'
(case/'case_summary.json').write_text(json.dumps(summary,indent=2))
print(json.dumps(checks,indent=2))
