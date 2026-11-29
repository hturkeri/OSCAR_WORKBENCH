"""Check direct radiation in the evaporating CHT case and its off control."""
import json
import re
import numpy as np
from check_cht import ROOT,latest,patch_value
from check_smoke import scalar_field
from table_query import Table

report={}
for name in ('methanolSprayWall','methanolSprayWallNoParcelRadiation'):
    case=ROOT/'tutorials/chtParcelRadiation'/name;time=latest(case)
    log=(case/'log.solver').read_text()
    assert '\nEnd' in log and 'FOAM FATAL' not in log
    f={k:scalar_field(time/'gas'/k,8) for k in ('T','ha','Zmean','Zvar','C','massSource',
        'parcelRadiationSource','parcelRadiationCorrection','FGM_hResidual','FGM_CResidual')}
    table=Table(case/'constant/gas/table.npz')
    hw=patch_value(time/'gas/ha','interface')
    _,v=table.query(f['Zmean'][-1],f['Zvar'][-1],f['C'][-1],hw)
    qg=v[table.names.index('lambda_W_m_K')]/v[table.names.index('cp_J_kg_K')]*(f['ha'][-1]-hw)*1600
    qr=patch_value(time/'gas/qr','interface')
    tg=patch_value(time/'gas/T','interface');ts=patch_value(time/'wall/T','interface')
    qs=(ts-scalar_field(time/'wall/T',8)[0])*1600
    assert abs(qg+qr-qs)/max(1,abs(qs))<.002
    assert abs(tg-ts)<.01
    assert max(abs(f['FGM_hResidual']))<.01 and max(abs(f['FGM_CResidual']))<1e-7
    rate=float(f['massSource'].mean()*.01*.002*.002)
    power=float(f['parcelRadiationSource'].mean()*.01*.002*.002)
    assert rate>0
    steps=len(re.findall(r'^Time = ',log,re.M))
    assert len(re.findall('Current mass in system',log))==steps
    if name.endswith('NoParcelRadiation'):
        assert max(abs(f['parcelRadiationSource']))==0
        assert max(abs(f['parcelRadiationCorrection']))==0
    else:
        assert power>0,'Hot gas must directly radiate to injected cold liquid'
    report[name]=dict(parcel_radiative_absorption_W=power,evaporation_kg_s=rate,
        interface_relative_flux_error=float(abs(qg+qr-qs)/max(1,abs(qs))),
        gas_temperature_min_K=float(min(f['T'])),gas_temperature_max_K=float(max(f['T'])),
        cloud_advances=steps)
(ROOT/'tests/cht_parcel_radiation_results.json').write_text(json.dumps(report,indent=2)+'\n')
print(json.dumps(report,indent=2))
