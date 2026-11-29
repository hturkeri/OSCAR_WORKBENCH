"""Independent realizable-EWT cases; never overwrite existing simulations."""
import make_ewt_tutorial as channel

channel.BASE=channel.ROOT/'tutorials/realizableEnhancedWallTreatment'
CASES=[('fine',80,100,True),('coarse',6,1,True),('coarseReference',6,1,False),
       ('outerEWT',6,1,False),('outerNative',6,1,False),('standardRegression',6,1,True)]
for name,ny,grading,fgm in CASES:
    channel.make(name,ny,grading,fgm)
    case=channel.BASE/name
    if name in ('coarse','coarseReference'):
        path=case/'system/controlDict'
        path.write_text(path.read_text().replace('endTime 1200;', 'endTime 2400;')
                        .replace('writeInterval 1200;', 'writeInterval 2400;'))
    if name=='fine':
        path=case/'system/fvSolution'
        path.write_text(path.read_text().replace('p .1;', 'p .3;').replace('".*" .5;', '".*" .5; U .7;'))
    if name!='standardRegression':
        path=case/'constant/turbulenceProperties'
        text=path.read_text().replace('fgmEWTKEpsilon','fgmEWTRealizableKEpsilon')
        text=text.replace('Prt .85;', 'Prt .85; writeEWTDiagnostics true;')
        if name in ('fine','coarse','coarseReference'):
            text=text.replace('Prt .85;', 'Prt .85; nutRelaxation .2;')
        if name.startswith('outer'):
            # Numerical outer-limit equivalence: w=1 and identical native wall
            # BCs eliminate all EWT modifications from the volume equations.
            text=text.replace('ReYStar 200; deltaReY 20;', 'ReYStar 1e-6; deltaReY 1e-7;')
            p=case/'0/nut'
            p.write_text(p.read_text().replace('fgmEWTNutWallFunction','nutkWallFunction'))
        if name=='outerNative':
            text=text.replace('fgmEWTRealizableKEpsilon','realizableKE')
        path.write_text(text)
    if name.startswith('outer') or name=='standardRegression':
        p=case/'system/controlDict'
        p.write_text(p.read_text().replace('endTime 1200;', 'endTime 20;')
                     .replace('writeInterval 1200;', 'writeInterval 20;'))
print(channel.BASE)
(channel.BASE/'Allrun').write_text('''#!/bin/bash
set -eo pipefail
cd "$(dirname "$0")"
for case in fine coarse coarseReference outerEWT outerNative standardRegression; do
    bash "$case/Allrun"
done
python3 ../../tests/check_realizable_ewt.py
''',newline='\n')
