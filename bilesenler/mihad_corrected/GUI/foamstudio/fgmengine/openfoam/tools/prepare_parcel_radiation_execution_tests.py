"""MPI, restart and rejected one-way configurations for parcel radiation."""
from pathlib import Path
import shutil
from make_cht_benchmarks import ROOT,write

source=ROOT/'tutorials/parcelRadiationValidation/heating'
for name in ('parcelRadiationParallel','parcelRadiationRestart','parcelRadiationInvalidG','parcelRadiationInvalidRelax'):
    case=ROOT/'tests'/name
    if case.exists():raise FileExistsError(case)
    case.mkdir(parents=True)
    for folder in ('0','constant','system'):
        shutil.copytree(source/folder,case/folder)
    commands='sprayFGMFoam > log.solver 2>&1\n'
    if name.endswith('Parallel'):
        write(case/'system/decomposeParDict','numberOfSubdomains 2; method simple; simpleCoeffs { n (2 1 1); delta .001; }')
        p=case/'system/controlDict';p.write_text(p.read_text().replace('endTime .1;','endTime .02;'),newline='\n')
        commands='decomposePar -force > log.decompose 2>&1\nmpirun -np 2 "$FGM_PROJECT_DIR/platforms/$WM_OPTIONS/bin/sprayFGMFoam" -parallel > log.solver 2>&1\nreconstructPar -latestTime > log.reconstruct 2>&1\n'
    elif name.endswith('Restart'):
        shutil.copytree(source/'0.04',case/'0.04')
        p=case/'system/controlDict';p.write_text(p.read_text().replace('startFrom startTime;','startFrom latestTime;'),newline='\n')
    else:
        p=case/'constant/sprayCloudProperties';text=p.read_text()
        text=text.replace('G cell;', 'G cellPoint;') if name.endswith('InvalidG') else text.replace('radiation explicit 1;','radiation explicit .5;')
        p.write_text(text,newline='\n')
        commands='if sprayFGMFoam > log.solver 2>&1; then echo "ERROR: invalid configuration accepted"; exit 1; fi\ngrep -q "Two-way FGM radiation requires" log.solver\n'
    (case/'Allrun').write_text('#!/bin/bash\nset -e\ncd "$(dirname "$0")"\nsource ../../env.sh || exit 1\n'
        'oscar_require_tools sprayFGMFoam ' + ('decomposePar reconstructPar ' if name.endswith('Parallel') else '') +
        '|| exit 1\n'+commands,newline='\n')
    print(case)
