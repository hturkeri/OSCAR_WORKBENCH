"""Copy a prepared methanol case into a NEW ignition tutorial directory."""
from pathlib import Path
import argparse
import re
import shutil

HERE = Path(__file__).resolve().parent


def prepare(source, target, region):
    source, target = Path(source).resolve(), Path(target).resolve()
    if not (source / 'constant/fgmTable').is_file():
        raise ValueError('Prepare the methanolSpray FGM table first (see README.md)')
    target.mkdir(parents=True, exist_ok=False)
    for name in ('0', 'constant', 'system'):
        shutil.copytree(source / name, target / name)
    cloud = target / 'constant/sprayCloudProperties'
    text = cloud.read_text()
    text = text.replace('transient no;', 'transient yes; allowSteadyCarrierTransient true;')
    text = re.sub(r'(explicit|semiImplicit)\s+\.5;', r'\1 1;', text)
    text = re.sub(r'maxTrackTime\s+[^;]+;', '', text)
    # Enough mass per parcel to exceed one physical 20 um droplet even in a
    # six-step smoke run. The parent evaporation case uses ten times less.
    text = text.replace('massFlowRate constant 1e-7;', 'massTotal 1e-6;')
    text = text.replace('parcelsPerInjector 20;', 'parcelsPerInjector 100000;')
    cloud.write_text(text)
    shutil.copy2(HERE / 'regions' / region, target / 'constant/fgmIgnitionProperties')
    shutil.copy2(HERE / 'topoSetDict', target / 'system/topoSetDict')
    control = target / 'system/controlDict'
    text = control.read_text()
    for key, value in [('endTime', '6e-5'), ('deltaT', '1e-5'), ('writeInterval', '1')]:
        text = re.sub(r'\b'+key+r'\s+[^;]+;', f'{key} {value};', text)
    text += '\nadjustTimeStep no;\n'
    control.write_text(text)
    (target / 'system/decomposeParDict').write_text('''FoamFile
{ version 2.0; format ascii; class dictionary; object decomposeParDict; }
numberOfSubdomains 2;
method simple;
simpleCoeffs { n (2 1 1); delta 0.001; }
''')
    (target / 'Allrun').write_text('''#!/bin/bash
set -eo pipefail
cd "$(dirname "$0")"
blockMesh > log.blockMesh 2>&1
topoSet > log.topoSet 2>&1
simpleSprayFGMFOAM > log.solver 2>&1
''')
    print(target)
    return target


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source', type=Path, default=HERE.parent / 'methanolSpray')
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--region', choices=['box', 'sphere', 'cylinder', 'cellZone'], default='sphere')
    args = parser.parse_args()
    prepare(args.source, args.output, args.region)
