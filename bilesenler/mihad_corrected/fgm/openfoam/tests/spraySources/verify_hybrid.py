"""Run after sourcing OpenFOAM and openfoam/env.sh; modifies only test case."""
from pathlib import Path
import json
import re
import subprocess
import sys

subprocess.run(['bash', Path(__file__).resolve().parents[2]/'env.sh', 'fgmSpraySourceTest'], check=True)
case = Path(sys.argv[1]).resolve()
cloud = case/'constant/sprayCloudProperties'
control = case/'system/controlDict'
original, original_control = cloud.read_text(), control.read_text()
results = []


def run(name, args, success, marker):
    result = subprocess.run(['fgmSpraySourceTest', '-case', str(case), *args],
                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    (case/f'log.{name}').write_text(result.stdout)
    passed = (result.returncode == 0) == success and marker in result.stdout
    results.append({'test': name, 'returncode': result.returncode, 'passed': passed})
    print(name, 'PASS' if passed else 'FAIL', flush=True)
    if not passed:
        raise RuntimeError(result.stdout[-4000:])


try:
    run('tracking', ['-transientTracking'], True, 'Hybrid transient tracking checks passed')
    run('sources', [], True, 'FGM spray source checks passed')
    control.write_text(original_control.replace('deltaT 1e-5;', 'deltaT 2e-5;'))
    run('tracking-double-dt', ['-transientTracking'], True, 'Hybrid transient tracking checks passed')
    run('sources-double-dt', [], True, 'FGM spray source checks passed')
    control.write_text(original_control)
    cloud.write_text(original.replace('rho explicit 1;', 'rho explicit 0.5;'))
    run('reject-scaled-source', [], False, 'requires source coefficient 1')
    disabled = original.replace('allowSteadyCarrierTransient true;', 'allowSteadyCarrierTransient false;')
    disabled = re.sub(r'massTotal ([\deE.+-]+);', r'massTotal \1; massFlowRate constant \1;', disabled)
    cloud.write_text(disabled)
    run('reject-disabled-compat', [], False, 'Transient tracking was disabled')
    # Existing steady mode still permits native relaxation and massFlowRate.
    steady = original.replace('transient yes;', 'transient no;')
    steady = re.sub(r'massTotal ([\deE.+-]+);', r'massFlowRate constant \1;', steady)
    cloud.write_text(steady.replace('rho explicit 1;', 'rho explicit 0.5;'))
    run('steady-regression', [], True, 'FGM spray source checks passed')
finally:
    cloud.write_text(original)
    control.write_text(original_control)
    (case/'verification.json').write_text(json.dumps(results, indent=2))
