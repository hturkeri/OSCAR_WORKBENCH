"""Real-table integration checks, including enthalpy-equation interface flux."""
from pathlib import Path
import sys
import json
import re
import numpy as np
from check_cht import latest,patch_value
from check_smoke import scalar_field
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tools'))
from table_query import Table

ROOT=Path(__file__).resolve().parents[1]

def check(base=None, output=None, radiation=False):
    report={}
    for name in ('methanolSprayWall','reactingGasWall'):
        case=Path(base or ROOT/'tutorials/chtValidation')/name;time=latest(case)
        log=(case/'log.solver').read_text();assert '\nEnd' in log and 'FOAM FATAL' not in log
        state=json.loads((case/'initial_state.json').read_text())
        f={k:scalar_field(time/'gas'/k,8) for k in ('Zmean','Zvar','C','ha','T','FGM_hResidual','FGM_CResidual')}
        table=Table(case/'constant/gas/table.npz')
        bc=[f[k][-1] for k in ('Zmean','Zvar','C')]+[patch_value(time/'gas/ha','interface')]
        _,v=table.query(*bc)
        k=v[table.names.index('lambda_W_m_K')];cp=v[table.names.index('cp_J_kg_K')]
        tg=patch_value(time/'gas/T','interface');ts=patch_value(time/'wall/T','interface')
        solid=scalar_field(time/'wall/T',8)
        qh=k/cp*(f['ha'][-1]-bc[3])*1600
        qs=(ts-solid[0])*1600
        qr=patch_value(time/'gas/qr','interface') if radiation else 0.
        qtotal=qh+qr
        for i in range(8):
            _,values=table.query(*(f[key][i] for key in ('Zmean','Zvar','C','ha')))
            assert abs(values[table.names.index('T_K')]-f['T'][i])<1e-5
        assert np.max(abs(f['FGM_hResidual']))<.01
        assert np.max(abs(f['FGM_CResidual']))<1e-7
        assert abs(tg-ts)<.01,(name,tg,ts)
        assert abs(qtotal-qs)/max(1,abs(qs))<.002,(name,qh,qs)
        assert abs(v[table.names.index('T_K')]-tg)<.01
        species=sum(scalar_field(time/'gas'/('fgm_'+s),8) for s in table.names if s.startswith('Y_'))
        assert np.max(abs(species-1))<1e-8
        result=dict(time=float(time.name),Tmin_K=float(f['T'].min()),Tmax_K=float(f['T'].max()),
                    gas_enthalpy_heat_flux_W_m2=float(qh),radiative_heat_flux_W_m2=float(qr),solid_heat_flux_W_m2=float(qs),
                    relative_interface_flux_error=float(abs(qtotal-qs)/max(1,abs(qs))),
                    interface_temperature_jump_K=float(tg-ts),maximum_h_residual_J_kg=float(max(abs(f['FGM_hResidual']))))
        if name=='reactingGasWall':
            gain=float(np.mean(f['C'])-state['C']);assert gain>0
            omega=scalar_field(time/'gas/fgm_omega_C_kg_m3_s',8);assert max(omega)>0
            result.update(mean_progress_gain=gain,maximum_omega_C_kg_m3_s=float(max(omega)))
        else:
            mass=scalar_field(time/'gas/massSource',8);zsource=scalar_field(time/'gas/ZSource',8)
            np.testing.assert_allclose(mass,zsource,rtol=1e-9,atol=1e-15)
            rate=float(mass.sum()*.01*.002*.002/8);assert rate>0
            steps=len(re.findall(r'^Time = ',log,re.M));clouds=len(re.findall('Current mass in system',log))
            assert steps==clouds,(steps,clouds)
            result.update(evaporation_rate_kg_s=rate,global_iterations=steps,cloud_advances=clouds)
        report[name]=result
    Path(output or ROOT/'tests/cht_validation_results.json').write_text(json.dumps(report,indent=2)+'\n')
    print(json.dumps(report,indent=2))

if __name__=='__main__':
    import argparse
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--base');p.add_argument('--output');p.add_argument('--radiation',action='store_true')
    args=p.parse_args();check(args.base,args.output,args.radiation)
