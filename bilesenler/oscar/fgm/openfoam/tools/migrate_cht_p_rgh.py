"""Migrate an FGM CHT case to the p_rgh solvers (chtMultiRegionFoam structure).

Since the FGM CHT solvers follow OpenFOAM v2106 chtMultiRegion(Simple)Foam, each
fluid region needs 0/<region>/p_rgh and the coupling iterations are read from
system/fvSolution (PIMPLE nOuterCorrectors / energyCoupling) instead of
controlDict nCouplingCorrectors.

  python3 migrate_cht_p_rgh.py CASE [CASE ...]

- 0/<fluid>/p_rgh is created as a copy of 0/<fluid>/p (same patch types). Review
  pressure BCs when gravity is non-zero: fixed-value patches then usually need
  prghPressure/fixedFluxPressure on p_rgh and calculated on p.
- controlDict nCouplingCorrectors N is removed. For the transient solver it
  becomes PIMPLE nOuterCorrectors N in system/fvSolution (N sweeps with one
  region outer corrector each, as before).
Existing p_rgh files are never overwritten.
"""
from pathlib import Path
import re
import sys


def fluid_regions(case):
    text = (case/'constant/regionProperties').read_text()
    match = re.search(r'fluid\s*\(([^)]*)\)', text)
    return match.group(1).split() if match else []


def migrate(case):
    case = Path(case)
    changed = []
    for region in fluid_regions(case):
        p = case/'0'/region/'p'
        prgh = case/'0'/region/'p_rgh'
        if p.is_file() and not prgh.exists():
            text = re.sub(r'(object\s+)p(\s*;)', r'\1p_rgh\2', p.read_text(), count=1)
            prgh.write_text(text, newline='\n')
            changed.append(str(prgh.relative_to(case)))
    control = case/'system/controlDict'
    text = control.read_text()
    match = re.search(r'\s*nCouplingCorrectors\s+(\d+)\s*;', text)
    if match:
        n = int(match.group(1))
        control.write_text(text.replace(match.group(0), '', 1), newline='\n')
        changed.append('system/controlDict')
        transient = 'chtMultiRegionReactingFGMFoam' in text
        solution = case/'system/fvSolution'
        if transient and solution.is_file():
            s = solution.read_text()
            if re.search(r'PIMPLE\s*\{[^}]*nOuterCorrectors', s):
                s = re.sub(r'(PIMPLE\s*\{[^}]*?nOuterCorrectors\s+)\d+', rf'\g<1>{n}', s, count=1)
            else:
                s = re.sub(r'PIMPLE\s*\{', f'PIMPLE {{ nOuterCorrectors {n};', s, count=1)
            solution.write_text(s, newline='\n')
            changed.append('system/fvSolution')
    return changed


if __name__ == '__main__':
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    for arg in sys.argv[1:]:
        print(arg, migrate(arg))
