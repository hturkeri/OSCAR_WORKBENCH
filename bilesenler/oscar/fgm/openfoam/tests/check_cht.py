"""Compare paired inert CHT results and independent steady series resistance."""
from pathlib import Path
import json
import re
import numpy as np
from check_smoke import scalar_field
from check_spray import patch_text

ROOT=Path(__file__).resolve().parents[1]

def latest(case):
    return max((p for p in case.iterdir() if p.is_dir() and re.fullmatch(r'[0-9.eE+-]+',p.name)),key=lambda p:float(p.name))

def patch_value(path,patch):
    text=patch_text(path.read_text(),patch)
    match=re.search(r'\bvalue\s+uniform\s+([^;]+);',text)
    if match:return float(match[1])
    match=re.search(r'\bvalue\s+nonuniform\s+List<scalar>\s+\d+\s*\((.*?)\)',text,re.S)
    values=np.fromstring(match[1],sep=' ')
    assert len(values)==1
    return float(values[0])

def check(base=None,output=None):
    base=Path(base or ROOT/'tutorials/chtBenchmarks')
    report={}
    for mode in ('steady','transient'):
        data={}
        for kind in ('reference','fgm'):
            case=base/(mode+'_'+kind);time=latest(case)
            log=(case/'log.solver').read_text()
            assert '\nEnd' in log and 'FOAM FATAL' not in log
            n=int(re.search(r'List<scalar>\s+(\d+)',(time/'gas/T').read_text())[1])
            gas=scalar_field(time/'gas/T',n);solid=scalar_field(time/'wall/T',n)
            tg=patch_value(time/'gas/T','interface');ts=patch_value(time/'wall/T','interface')
            dx=.01/n
            qg=.1*(gas[-1]-tg)/(dx/2)
            qs=(ts-solid[0])/(dx/2)
            data[kind]=dict(time=float(time.name),gas=gas,solid=solid,interface_T_K=tg,
                           interface_temperature_jump_K=tg-ts,gas_heat_flux_W_m2=qg,
                           solid_heat_flux_W_m2=qs,heat_flux_mismatch_W_m2=qg-qs)
            assert abs(tg-ts)<1e-4
            assert abs(qg-qs)<max(.002,abs(qg)*1e-4),(mode,kind,qg,qs)
            if kind=='fgm':
                assert np.max(abs(scalar_field(time/'gas/FGM_hResidual',n)))<.01
                assert np.max(abs(scalar_field(time/'gas/fgm_omega_C_kg_m3_s',n)))<1e-12
        a,b=data['fgm'],data['reference']
        error=max(np.max(abs(a['gas']-b['gas'])),np.max(abs(a['solid']-b['solid'])))
        assert error<.01,(mode,error)
        flux_error=abs(a['gas_heat_flux_W_m2']-b['gas_heat_flux_W_m2'])
        assert flux_error<.01,(mode,flux_error)
        result=dict(maximum_temperature_difference_K=float(error),
                    interface_flux_difference_W_m2=float(flux_error),
                    interface_flux_relative_difference=float(flux_error/max(abs(b['gas_heat_flux_W_m2']),1e-12)))
        if mode=='steady':
            q=100/(.01/.1+.01/1)
            t=400-q*.01/.1
            x=(np.arange(n)+.5)*.01/n
            exactgas=400-q*x/.1;exactsolid=t-q*x
            e=max(np.max(abs(a['gas']-exactgas)),np.max(abs(a['solid']-exactsolid)))
            assert e<.001 and abs(a['gas_heat_flux_W_m2']-q)<.01
            result.update(analytic_heat_flux_W_m2=q,analytic_interface_T_K=t,maximum_analytic_temperature_error_K=float(e))
        result.update({k:{key:value for key,value in v.items() if key not in ('gas','solid')} for k,v in data.items()})
        report[mode]=result
    output=Path(output or ROOT/'tests/cht_results.json')
    output.write_text(json.dumps(report,indent=2)+'\n')
    print(json.dumps(report,indent=2))
    return report

if __name__=='__main__':
    import argparse
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--base');p.add_argument('--output')
    args=p.parse_args();check(args.base,args.output)
