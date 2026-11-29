"""Independent checks of the actual methanol spray run and carrier thermo."""
from pathlib import Path
import argparse
import json
import re
import sys
import numpy as np
import cantera as ct
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tools'))
from table_query import Table
from check_smoke import scalar_field


def patch_text(text, name):
    match=re.search(r'\b'+re.escape(name)+r'\s*\{',text)
    if not match: raise ValueError('Missing patch '+name)
    start=match.end(); depth=1
    for i in range(start,len(text)):
        depth += (text[i]=='{')-(text[i]=='}')
        if depth==0: return text[start:i]
    raise ValueError('Unclosed patch '+name)


def check(case,output):
    case=Path(case)
    log=(case/'log.simpleSprayFGMFOAM').read_text(encoding='utf-8')
    assert '\nEnd' in log and 'FOAM FATAL' not in log
    latest=max((p for p in case.iterdir() if p.is_dir() and p.name.isdigit()),key=lambda p:int(p.name))
    n=320; volume=.1*.01*.01/n
    fields={k:scalar_field(latest/k,n) for k in ('Zmean','Zvar','C','ha','T','p','g','cNorm','eta',
                'massSource','ZSource','CSource','formationSource','FGM_hResidual','FGM_CResidual')}
    cfg=json.loads((case/'constant/tableMetadata.json').read_text(encoding='utf-8'))['source_metadata']['config']
    gas=ct.Solution(cfg['mechanism']);gas.TPX=298.15,cfg['pressure'],'CH3OH:1'
    hf=gas.enthalpy_mass
    np.testing.assert_allclose(fields['ZSource'],fields['massSource'],rtol=1e-10,atol=1e-15)
    np.testing.assert_allclose(fields['CSource'],0,atol=1e-14)
    np.testing.assert_allclose(fields['formationSource'],hf*fields['massSource'],rtol=1e-7,atol=1e-9)
    mass=float(fields['massSource'].sum()*volume)
    assert .99e-7 < mass < 1.001e-7, mass
    phi=(latest/'phi').read_text();boundary=(case/'constant/polyMesh/boundary').read_text()
    net_flux=0.
    for patch in ('inlet','outlet','sides'):
        body=patch_text(phi,patch)
        uniform=re.search(r'value\s+uniform\s+([^;]+);',body)
        if uniform:
            faces=int(re.search(r'nFaces\s+(\d+)',patch_text(boundary,patch))[1])
            net_flux+=float(uniform[1])*faces
        else:
            values=re.search(r'value\s+nonuniform\s+List<scalar>\s+\d+\s*\((.*?)\)',body,re.S)
            net_flux+=np.fromstring(values[1],sep=' ').sum()
    assert abs(net_flux-mass)<1e-10, (net_flux,mass)
    table=Table(case/'constant/table.npz')
    coords=np.column_stack([fields['Zmean'],fields['g'],fields['cNorm'],fields['eta']])
    for i in range(n):
        expected, values=table.query(fields['Zmean'][i],fields['Zvar'][i],fields['C'][i],fields['ha'][i])
        np.testing.assert_allclose(coords[i],expected,atol=1e-8,rtol=1e-6)
    values=table.interp(coords)
    np.testing.assert_allclose(fields['T'],values[:,table.names.index('T_K')],atol=1e-5,rtol=1e-8)
    y=sum(scalar_field(latest/('fgm_'+name),n) for name in table.names if name.startswith('Y_'))
    np.testing.assert_allclose(y,1,atol=1e-8)
    result=dict(iterations=int(latest.name),cells=n,evaporated_mass_kg_s=mass,
        net_boundary_mass_flux_kg_s=float(net_flux),mass_balance_error_kg_s=float(net_flux-mass),
        Tmin_K=float(fields['T'].min()),Tmax_K=float(fields['T'].max()),
        formation_source_W=float(fields['formationSource'].sum()*volume),
        maximum_h_residual_J_kg=float(abs(fields['FGM_hResidual']).max()),
        maximum_C_residual=float(abs(fields['FGM_CResidual']).max()),
        max_species_sum_error=float(abs(y-1).max()),table_lookup_verified=True,
        scope='Integration and conservation test; not a validated or converged spray flame')
    carrier_file=case/'carrier_checks.txt'
    if carrier_file.exists():
        checks=np.loadtxt(carrier_file)
        for i,t,mw,cp,ha,hc in checks:
            i=int(i)
            # OpenFOAM selects the high polynomial at exactly Tcommon;
            # Cantera selects the low one. Probe the same side of that join.
            eval_t=np.nextafter(t,np.inf) if gas.species(i).thermo.coeffs[0]==t else t
            gas.TPX=eval_t,101325.,{gas.species_name(i):1}
            np.testing.assert_allclose([mw,cp,ha],[gas.molecular_weights[i],gas.cp_mass,gas.enthalpy_mass],rtol=2e-6,atol=.02)
            gas.TP=298.15,101325.
            np.testing.assert_allclose(hc,gas.enthalpy_mass,rtol=2e-6,atol=.02)
        result['carrier_species_temperature_checks']=len(checks)
    Path(output).write_text(json.dumps(result,indent=2)+'\n',encoding='utf-8')
    print(json.dumps(result,indent=2))


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('case');p.add_argument('output')
    args=p.parse_args();check(args.case,args.output)
