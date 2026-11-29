"""Compare reconstructed MPI fields and restarted transient CHT fields."""
from pathlib import Path
import json
import numpy as np
from check_cht import latest
from check_smoke import scalar_field

ROOT=Path(__file__).resolve().parents[1]

def compare(a,b):
    for case in (a,b):
        text=(case/'log.solver').read_text()
        assert '\nEnd' in text and 'FOAM FATAL' not in text
    a,b=latest(a),latest(b)
    assert float(a.name)==float(b.name)
    errors={}
    for region in ('gas','wall'):
        for field in (('T','ha','p','Zmean','Zvar','C') if region=='gas' else ('T',)):
            delta=float(np.max(abs(scalar_field(a/region/field,8)-scalar_field(b/region/field,8))))
            assert delta<(.02 if field in ('p','ha') else .001),(region,field,delta)
            errors[region+'/'+field]=delta
    return errors

if __name__=='__main__':
    report={mode:compare(ROOT/'tutorials/chtBenchmarks'/(mode+'_fgm'),ROOT/'tests'/('chtParallel_'+mode))
            for mode in ('steady','transient')}
    report['restart']=compare(ROOT/'tests/chtRestart',ROOT/'tests/chtContinuous')
    (ROOT/'tests/cht_parallel_restart_results.json').write_text(json.dumps(report,indent=2)+'\n')
    print(json.dumps(report,indent=2))
