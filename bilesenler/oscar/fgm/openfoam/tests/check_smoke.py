"""Check actual written CFD fields against the PDF table and conservation bounds."""
from pathlib import Path
import argparse
import json
import re
import sys
import numpy as np
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tools'))
from table_query import Table

def scalar_field(path,n):
    text=path.read_text()
    match=re.search(r'internalField\s+uniform\s+([^;]+);',text)
    if match:return np.full(n,float(match[1]))
    match=re.search(r'internalField\s+nonuniform\s+List<scalar>\s+(\d+)\s*\((.*?)\)\s*;',text,re.S)
    if not match:raise ValueError(f'Cannot read {path}')
    v=np.fromstring(match[2],sep=' ')
    assert len(v)==int(match[1])==n and np.isfinite(v).all()
    return v

def check(case,log,output):
    case=Path(case);text=Path(log).read_text()
    assert '\nEnd' in text and 'FOAM FATAL' not in text
    times=[p for p in case.iterdir() if p.is_dir() and re.fullmatch(r'[0-9.eE+-]+',p.name)]
    latest=max(times,key=lambda p:float(p.name));assert float(latest.name)>0
    ttext=(latest/'T').read_text();n=int(re.search(r'List<scalar>\s+(\d+)',ttext)[1])
    fields={name:scalar_field(latest/name,n) for name in ('Zmean','Zvar','C','ha','p','rho','T','g','cNorm','eta','FGM_hResidual','FGM_CResidual')}
    table=Table(case/'constant/table.npz')
    coords=np.column_stack([np.clip(fields['Zmean'],0,1),fields['g'],fields['cNorm'],fields['eta']])
    values=table.interp(coords)
    for i in np.unique(np.linspace(0,n-1,min(n,128)).astype(int)):
        expected,_=table.query(fields['Zmean'][i],fields['Zvar'][i],fields['C'][i],fields['ha'][i])
        np.testing.assert_allclose(coords[i],expected,rtol=2e-7,atol=1e-8)
    metadata=json.loads((case/'constant/tableMetadata.json').read_text())
    pref=metadata['source_metadata']['config']['pressure']
    np.testing.assert_allclose(fields['T'],values[:,table.names.index('T_K')],rtol=1e-8,atol=1e-5)
    np.testing.assert_allclose(fields['rho'],values[:,table.names.index('rho_kg_m3')]*fields['p']/pref,rtol=1e-8,atol=1e-8)
    y=sum(scalar_field(latest/('fgm_'+name),n) for name in table.names if name.startswith('Y_'))
    assert np.max(abs(y-1))<1e-8
    result=dict(time=float(latest.name),cells=n,temperature_min_K=float(fields['T'].min()),temperature_max_K=float(fields['T'].max()),
                max_relative_pressure_deviation=float(np.max(abs(fields['p']/pref-1))),
                max_enthalpy_lookup_residual_J_kg=float(np.max(abs(fields['FGM_hResidual']))),
                max_progress_lookup_residual=float(np.max(abs(fields['FGM_CResidual']))),
                max_species_sum_error=float(np.max(abs(y-1))),T_rho_lookup_verified=True,
                scope='Short startup integration, not a converged or experimentally validated Sandia flame')
    Path(output).write_text(json.dumps(result,indent=2),encoding='utf-8')
    print(json.dumps(result,indent=2))

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('case');p.add_argument('log');p.add_argument('output')
    a=p.parse_args();check(a.case,a.log,a.output)
