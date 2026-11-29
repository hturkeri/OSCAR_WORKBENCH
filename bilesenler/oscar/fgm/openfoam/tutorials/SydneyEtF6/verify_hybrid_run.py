"""Check constant injection rate from the native cloud's per-injector totals."""
from pathlib import Path
import json
import math
import re
import sys

case = Path(sys.argv[1])
log = (case/'log.hybrid').read_text(encoding='utf-8')
rates = json.loads((case/'injection_rates.json').read_text())
parts = re.split(r'(?m)^Time = ([\deE.+-]+)\s*$', log)
steps = []
for index in range(1, len(parts), 2):
    time, block = float(parts[index]), parts[index+1]
    injected = [float(x) for x in re.findall(r'- mass introduced\s*=\s*([\deE.+-]+)', block)]
    assert len(injected) == len(rates), (len(injected), len(rates))
    for actual, rate in zip(injected, rates.values()):
        assert math.isclose(actual, rate*time, rel_tol=2e-10, abs_tol=1e-25), (actual, rate*time)
    steps.append(dict(time_s=time, injected_mass_kg=sum(injected),
                      expected_mass_kg=sum(rates.values())*time,
                      parcels=int(re.search(r'Current number of parcels\s*=\s*(\d+)',block)[1])))
assert len(steps) >= 3 and log.rstrip().endswith('End')
assert 'Mesh OK.' in (case/'log.checkMesh').read_text()
report = dict(passed=True, checks=['mesh', 'three steady-carrier steps',
                                 'all 48 injectors: cumulative mass = rate * time'], steps=steps,
              limitation='Short integration test, not an experimental validation')
(case/'hybrid_smoke_report.json').write_text(json.dumps(report,indent=2),encoding='utf-8')
(case/'log.hybrid-smoke').write_text(log,encoding='utf-8')
print(json.dumps(report,indent=2))
