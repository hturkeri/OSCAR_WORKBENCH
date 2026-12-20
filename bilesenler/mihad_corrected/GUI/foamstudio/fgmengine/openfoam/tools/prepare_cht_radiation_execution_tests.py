"""Prepare MPI and restart tests after the coarse serial CHT benchmarks."""
from pathlib import Path
import shutil
ROOT=Path(__file__).resolve().parents[1]

def clone(source,destination,parts):
    if destination.exists():raise FileExistsError(destination)
    destination.mkdir(parents=True)
    for part in parts:shutil.copytree(source/part,destination/part)

if __name__=='__main__':
    for mode in ('steady','transient'):
        case=ROOT/'tests'/('chtRadiationParallel_'+mode)
        clone(ROOT/'tutorials/chtRadiation'/(mode+'_fgm'),case,('0','constant','system'))
        (case/'system/decomposeParDict').write_text('FoamFile { version 2.0; format ascii; class dictionary; object decomposeParDict; }\nnumberOfSubdomains 2; method simple; simpleCoeffs { n (2 1 1); delta .001; }\n')
        solver='chtMultiRegionSimpleSprayFGMFoam' if mode=='steady' else 'chtMultiRegionReactingFGMFoam'
        (case/'Allrun').write_text(f'''#!/bin/bash
set -eo pipefail
cd "$(dirname "$0")"
source ../../env.sh || exit 1
oscar_require_tools decomposePar reconstructPar {solver} || exit 1
decomposePar -allRegions -force > log.decompose 2>&1
mpirun -np 2 "$FGM_PROJECT_DIR/platforms/$WM_OPTIONS/bin/{solver}" -parallel > log.solver 2>&1
reconstructPar -allRegions -latestTime > log.reconstruct 2>&1
''',newline='\n')
    for restart in (False,True):
        case=ROOT/'tests'/('chtRadiationRestart' if restart else 'chtRadiationContinuous')
        clone(ROOT/'tutorials/chtRadiation/transient_fgm',case,('0','constant','system')+(('0.02',) if restart else ()))
        p=case/'system/controlDict'
        text=p.read_text().replace('endTime 0.02;','endTime 0.025;').replace('writeInterval 20;','writeInterval 1;')
        if restart:text=text.replace('startFrom startTime;','startFrom latestTime;')
        p.write_text(text,newline='\n')
        (case/'Allrun').write_text('''#!/bin/bash
set -eo pipefail
cd "$(dirname "$0")"
source ../../env.sh || exit 1
oscar_require_tools chtMultiRegionReactingFGMFoam || exit 1
chtMultiRegionReactingFGMFoam > log.solver 2>&1
''',newline='\n')
