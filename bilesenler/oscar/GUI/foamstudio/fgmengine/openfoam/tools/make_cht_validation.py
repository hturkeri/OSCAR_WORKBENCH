"""Integration cases with real tables: methanol spray and reacting heptane gas."""
from pathlib import Path
import json
import shutil
import numpy as np
import make_cht_benchmarks as bench

ROOT=bench.ROOT
bench.BASE=ROOT/'tutorials/chtValidation'

def prepare(name,transient):
    case=bench.make(name,transient,True,n=8)
    source=ROOT/'tutorials'/('aachenBombFGM' if transient else 'methanolSpray')/'constant'
    dest=case/'constant/gas'
    for filename in ('fgmTable','table.npz','tableMetadata.json','fgmCarrierThermo','thermophysicalProperties'):
        shutil.copy2(source/filename,dest/filename)
    a=np.load(dest/'table.npz');names=list(a['columns']);v=a['values']
    if transient:
        iz=int(np.argmin(abs(a['Zmean']-.06245697387423677)))
        ic=int(np.argmin(abs(a['c']-.25)))
        row=v[iz,0,ic,int(np.argmin(abs(a['eta'])))];z=float(a['Zmean'][iz]);pressure=5e6
    else:
        row=v[0,0,0,int(np.argmin(abs(a['eta'])))];z=0.;pressure=101325.
    state={n:float(row[names.index(n)]) for n in ('T_K','h_J_kg','C','omega_C_kg_m3_s')}
    temp=state['T_K'];h=state['h_J_kg'];C=state['C'];cold=temp-50
    for name,value in [('Zmean',z),('Zvar',0),('C',C),('ha',h),('p',pressure),('p_rgh',pressure),('T',temp)]:
        p=case/'0/gas'/name
        s=p.read_text()
        import re
        s=re.sub(r'internalField uniform [^;]+;',f'internalField uniform {value:.16g};',s)
        if name=='ha':s=s.replace('350000',f'{h:.16g}')
        s=re.sub(r'outside \{.*?\}',f'outside {{ type {"calculated" if name=="T" else "fixedValue"}; value uniform {value:.16g}; }}',s)
        if name=='T':s=s.replace('value uniform 350;',f'value uniform {temp:.16g};')
        p.write_text(s,newline='\n')
    p=case/'0/wall/T';s=p.read_text().replace('internalField uniform 350;',f'internalField uniform {cold:.16g};').replace('value uniform 300;',f'value uniform {cold:.16g};').replace('value uniform 350;',f'value uniform {cold:.16g};');p.write_text(s,newline='\n')
    # Coupling iterations live in system/fvSolution as in chtMultiRegionFoam.
    psys=case/'system/fvSolution'
    if transient:psys.write_text(psys.read_text().replace('nOuterCorrectors 12','nOuterCorrectors 4'),newline='\n')
    p=case/'system/controlDict';s=p.read_text()
    if transient:s=s.replace('endTime 0.02','endTime 0.000002').replace('deltaT 0.001','deltaT 0.0000001')
    else:
        s=s.replace('endTime 500','endTime 100').replace('writeInterval 500','writeInterval 100')
        shutil.copy2(source/'sprayCloudProperties',dest/'sprayCloudProperties')
        pcloud=dest/'sprayCloudProperties';text=pcloud.read_text().replace('massFlowRate constant 1e-7','massFlowRate constant 1e-10')
        pcloud.write_text(text,newline='\n')
        # Relax scalar/momentum equations for the active steady cloud.
        psol=case/'system/gas/fvSolution';psol.write_text(psol.read_text().replace('equations { ".*" 0.7;', 'equations { ".*" .5;').replace('fields { p 0.3; p_rgh 0.3; rho 0.7;', 'fields { p 1; p_rgh 1; rho 1;'),newline='\n')
    p.write_text(s,newline='\n')
    (case/'initial_state.json').write_text(json.dumps(dict(Z=z,p=pressure,**state),indent=2))
    return case

if __name__=='__main__':
    print(prepare('methanolSprayWall',False))
    print(prepare('reactingGasWall',True))
