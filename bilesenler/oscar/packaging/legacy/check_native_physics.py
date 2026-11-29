"""Independent physics checks of the Windows-computed radiation examples."""
from pathlib import Path
import sys,json,shutil,re,numpy as np
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'openfoam/tests'))
from check_parcel_radiation import check
from check_cht_radiation import independent_solution
from check_smoke import scalar_field
case=ROOT/'output/native-features/parcelHeating'
shutil.copy2(ROOT/'openfoam/tutorials/parcelRadiationValidation/heating/initial_state.json',case/'initial_state.json')
shutil.copy2(case/'log.native-2',case/'log.solver')
report,_=check(case)
(case.parent/'parcel-energy-report.json').write_text(json.dumps(report,indent=2))
case=ROOT/'output/native-features/radSteady/500';s=case/'gas/T'
n=int(re.search(r'List<scalar>\s+(\d+)',s.read_text())[1]);x=(np.arange(n)+.5)*.01/n
exact=independent_solution();gas=scalar_field(s,n);solid=scalar_field(case/'wall/T',n)
tw=exact.sol(.01)[0];solid_exact=tw-(tw-300)*x/.01
error=float(max(max(abs(gas-exact.sol(x)[0])),max(abs(solid-solid_exact))))
assert error<.3,error
(case.parent.parent/'cht-bvp-report.json').write_text(json.dumps({'max_temperature_error_K':error,'threshold_K':.3},indent=2))
print('NATIVE_PHYSICS_OK',report['maximum_ODE_temperature_error_K'],error)
