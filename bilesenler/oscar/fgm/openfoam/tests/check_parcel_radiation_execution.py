"""Compare MPI/restart temperatures and conservative radiation diagnostics."""
import json
import numpy as np
from check_parcel_radiation import ROOT,parcel_field
from check_smoke import scalar_field

source=ROOT/'tutorials/parcelRadiationValidation/heating'
report={}
for name,time in [('parcelRadiationParallel','0.02'),('parcelRadiationRestart','0.1')]:
    case=ROOT/'tests'/name
    assert '\nEnd' in (case/'log.solver').read_text()
    errors={}
    for f in ('T','p','ha','G','parcelRadiationSource','parcelRadiationCorrection'):
        error=float(max(abs(scalar_field(source/time/f,2)-scalar_field(case/time/f,2))))
        assert error<(.001 if f in ('p','ha','G') else 1e-4),(name,f,error)
        errors[f]=error
    for f in ('T','d','nParticle'):
        error=float(max(abs(np.sort(parcel_field(source/time/'lagrangian/sprayCloud'/f))-
                            np.sort(parcel_field(case/time/'lagrangian/sprayCloud'/f)))))
        assert error<1e-6,(name,f,error)
        errors['parcel/'+f]=error
    report[name]=errors
for name in ('parcelRadiationInvalidG','parcelRadiationInvalidRelax'):
    log=(ROOT/'tests'/name/'log.solver').read_text()
    assert 'FOAM FATAL' in log and 'Two-way FGM radiation requires' in log
    report[name]='rejected as intended'
(ROOT/'tests/parcel_radiation_execution_results.json').write_text(json.dumps(report,indent=2)+'\n')
print(json.dumps(report,indent=2))
