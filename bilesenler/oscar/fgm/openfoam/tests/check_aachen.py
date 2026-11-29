"""Closed-bomb transient mass conservation and independent FGM lookup checks."""
from pathlib import Path
import argparse
import json
import re
import sys
import numpy as np
import cantera as ct
from check_smoke import scalar_field
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tools'))
from table_query import Table


def check(case,log,output):
    case=Path(case); text=Path(log).read_text()
    assert '\nEnd' in text and 'FOAM FATAL' not in text
    times=[p for p in case.iterdir() if p.is_dir() and re.fullmatch(r'[0-9.eE+-]+',p.name)]
    latest=max(times,key=lambda p:float(p.name))
    n=int(re.search(r'List<scalar>\s+(\d+)',(latest/'T').read_text())[1])
    volume=.02*.02*.1
    f={k:scalar_field(latest/k,n) for k in ('Zmean','Zvar','C','ha','T','rho','p','g','cNorm','eta','massSource','ZSource','CSource','formationSource','FGM_hResidual','FGM_CResidual')}
    table=Table(case/'constant/table.npz')
    coords=np.column_stack([np.clip(f['Zmean'],0,1),f['g'],f['cNorm'],f['eta']])
    val=table.interp(coords)
    np.testing.assert_allclose(f['T'],val[:,table.names.index('T_K')],rtol=1e-8,atol=1e-5)
    np.testing.assert_allclose(f['rho'],val[:,table.names.index('rho_kg_m3')]*f['p']/5e6,rtol=1e-8,atol=1e-7)
    for i in np.unique(np.linspace(0,n-1,128).astype(int)):
        expected,_=table.query(f['Zmean'][i],f['Zvar'][i],f['C'][i],f['ha'][i])
        np.testing.assert_allclose(coords[i],expected,rtol=1e-6,atol=1e-8)
    y=sum(scalar_field(latest/('fgm_'+s),n) for s in table.names if s.startswith('Y_'))
    np.testing.assert_allclose(y,1,atol=1e-8)
    cfg=json.loads((case/'constant/tableMetadata.json').read_text())['source_metadata']['config']
    gas=ct.Solution(cfg['mechanism']);gas.TPY=800,5e6,{'O2':.234,'N2':.766}
    _,initial=table.query(0,0,0,gas.enthalpy_mass)
    initial_mass=initial[table.names.index('rho_kg_m3')]*volume
    def last(pattern):return float(re.findall(pattern,text)[-1])
    injected=last(r'mass introduced\s*=\s*([\deE.+-]+)')
    liquid=last(r'Current mass in system\s*=\s*([\deE.+-]+)')
    evaporated=last(r'Mass transfer phase change\s*=\s*([\deE.+-]+)')
    gas_gain=float(f['rho'].mean()*volume-initial_mass)
    assert evaporated>0 and injected>evaporated
    assert abs(injected-liquid-evaporated)<max(1e-14,injected*1e-8)
    assert abs(gas_gain-evaporated)<max(2e-12,evaporated*2e-4),(gas_gain,evaporated)
    # There must be one cloud advancement per time step, not per outer PIMPLE iteration.
    steps=len(re.findall(r'^Time = ',text,re.M))
    clouds=len(re.findall(r'Current mass in system\s*=',text))
    assert clouds==steps,(clouds,steps)
    np.testing.assert_allclose(f['ZSource'],f['massSource'],rtol=1e-9,atol=1e-14)
    np.testing.assert_allclose(f['CSource'],0,atol=1e-14)
    gas.TPX=298.15,5e6,'C7H16:1'
    np.testing.assert_allclose(f['formationSource'],gas.enthalpy_mass*f['massSource'],rtol=1e-8,atol=1e-8)
    r=dict(time_s=float(latest.name),cells=n,time_steps=steps,cloud_advances=clouds,
        injected_kg=injected,liquid_kg=liquid,evaporated_kg=evaporated,gas_mass_gain_kg=gas_gain,
        gas_mass_balance_error_kg=gas_gain-evaporated,Tmin_K=float(f['T'].min()),Tmax_K=float(f['T'].max()),
        pmin_Pa=float(f['p'].min()),pmax_Pa=float(f['p'].max()),
        maximum_h_lookup_residual_J_kg=float(abs(f['FGM_hResidual']).max()),
        maximum_C_lookup_residual=float(abs(f['FGM_CResidual']).max()),
        max_species_sum_error=float(abs(y-1).max()),table_lookup_verified=True,
        scope='Coarse-mesh startup integration, not full 10 ms or experimental ignition validation')
    Path(output).write_text(json.dumps(r,indent=2)+'\n');print(json.dumps(r,indent=2))


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('case');p.add_argument('log');p.add_argument('output')
    a=p.parse_args();check(a.case,a.log,a.output)
